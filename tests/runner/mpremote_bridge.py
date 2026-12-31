"""Bridge to execute driver tests on a real board via mpremote."""

import json
import queue
import subprocess
import threading
import time
from pathlib import Path

# Root of the project
PROJECT_ROOT = Path(__file__).parent.parent.parent


def _i2c_init_code(i2c_config):
    """Generate MicroPython code to initialize I2C from config.

    Supports both pyboard-style (id only) and ESP32-style (id + scl/sda/freq).
    """
    bus_id = i2c_config.get("id", 0)
    if "scl" in i2c_config and "sda" in i2c_config:
        freq = i2c_config.get("freq", 400000)
        return (
            "from machine import I2C, Pin\n"
            f"i2c = I2C({bus_id}, scl=Pin({i2c_config['scl']}), "
            f"sda=Pin({i2c_config['sda']}), freq={freq})"
        )
    return f"from machine import I2C\ni2c = I2C({bus_id})"


class MpremoteBridge:
    """Executes driver methods on a MicroPython board via mpremote.

    Args:
        port: serial port (e.g. /dev/ttyACM0). None for auto-detect.
    """

    def __init__(self, port=None):
        self.port = port

    def _command(self, code, mount_dir=None):
        """Build the mpremote command line that executes ``code``.

        The soft reset gives each run a clean interpreter: since 1.30, mpremote
        keeps the variables and the imported modules of the previous command.
        """
        cmd = ["mpremote"]
        if self.port:
            cmd += ["connect", self.port]
        cmd.append("soft-reset")
        if mount_dir:
            cmd += ["mount", str(mount_dir)]
        cmd += ["exec", code]
        return cmd

    def _run(self, code, mount_dir=None, timeout=30):
        """Execute MicroPython code on the board and return stdout.

        Args:
            mount_dir: local directory to mount on the board before exec.
            timeout: seconds allowed for the whole run.
        """
        cmd = self._command(code, mount_dir)

        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
        if result.returncode != 0:
            stderr = result.stderr.strip()
            stdout = result.stdout.strip()
            parts = [p for p in (stderr, stdout) if p]
            detail = "\n".join(parts) or "(no output)"
            raise RuntimeError(f"mpremote failed: {detail}")
        # mpremote mount adds "Local directory ... is mounted at /remote"
        # to stdout; filter it out and keep only the script output
        lines = [
            line
            for line in result.stdout.strip().splitlines()
            if not line.startswith("Local directory ")
        ]
        return "\n".join(lines)

    def _driver_dir(self, driver_name):
        """Return the local lib path for a driver."""
        return PROJECT_ROOT / "lib" / driver_name

    def call_method(
        self,
        driver_name,
        driver_class,
        i2c_config,
        method,
        args=None,
        i2c_address=None,
        module_name=None,
        hardware_init=None,
    ):
        """Call a method on a driver instance and return the result."""
        mod = module_name or driver_name
        args_str = ", ".join(repr(a) for a in (args or []))
        i2c_init = _i2c_init_code(i2c_config)
        if hardware_init is not None:
            dev_init = hardware_init + "\n"
        elif i2c_address is not None:
            dev_init = f"dev = {driver_class}(i2c, address={i2c_address!r})\n"
        else:
            dev_init = f"dev = {driver_class}(i2c)\n"
        code = (
            f"import json\n"
            f"{i2c_init}\n"
            f"from {mod}.device import {driver_class}\n"
            f"{dev_init}"
            f"result = dev.{method}({args_str})\n"
            f"print(json.dumps(result))"
        )
        output = self._run(code, mount_dir=self._driver_dir(driver_name))
        return json.loads(output)

    def read_register(self, i2c_config, i2c_address, register, nbytes=1):
        """Read a register directly from the I2C bus."""
        i2c_init = _i2c_init_code(i2c_config)
        code = (
            f"import json\n"
            f"{i2c_init}\n"
            f"data = i2c.readfrom_mem({i2c_address}, {register}, {nbytes})\n"
            f"print(json.dumps(list(data)))"
        )
        output = self._run(code)
        result = json.loads(output)
        if nbytes == 1:
            return result[0]
        return result

    def run_script(
        self,
        driver_name,
        driver_class,
        i2c_config,
        script,
        module_name=None,
        hardware_init=None,
        i2c_address=None,
        mount_dir=None,
    ):
        """Run a custom MicroPython script with driver context.

        The script has access to ``i2c`` and ``dev`` variables and must
        set a ``result`` variable.  The method returns the JSON-decoded
        value of ``result`` (only the last line of stdout is parsed).

        When ``hardware_init`` is provided it takes precedence over
        ``i2c_address`` for device construction.
        """
        mod = module_name or driver_name
        i2c_init = _i2c_init_code(i2c_config)
        if hardware_init is not None:
            dev_init = hardware_init + "\n"
        elif i2c_address is not None:
            dev_init = f"dev = {driver_class}(i2c, address={i2c_address!r})\n"
        else:
            dev_init = f"dev = {driver_class}(i2c)\n"
        code = (
            f"import json\n"
            f"{i2c_init}\n"
            f"from {mod}.device import {driver_class}\n"
            f"{dev_init}"
            f"{script}\n"
            f"print(json.dumps(result))"
        )
        if mount_dir is None:
            mount_dir = self._driver_dir(driver_name)
        else:
            # When mounting lib/, add sub-paths for all driver directories
            extra_paths = "import sys\n"
            for child in sorted(mount_dir.iterdir()):
                if child.is_dir() and not child.name.startswith("."):
                    extra_paths += f"sys.path.insert(0, '/remote/{child.name}')\n"
            code = extra_paths + code
        output = self._run(code, mount_dir=mount_dir)
        # Parse only the last non-empty line as JSON to ignore stray output
        last_line = output.strip().rsplit("\n", 1)[-1]
        return json.loads(last_line)

    @staticmethod
    def _raw_script_code(script):
        """Wrap a raw script so that it prints ``result`` as JSON."""
        return f"import json\n{script}\nprint(json.dumps(result))"

    def run_raw_script(self, script, mount_dir=None, timeout=30):
        """Run a raw MicroPython script on the board without driver context.

        The script must set a ``result`` variable.  Returns the
        JSON-decoded value of ``result``.

        Args:
            mount_dir: optional local directory to mount on the board.
            timeout: seconds allowed for the whole run.
        """
        code = self._raw_script_code(script)
        output = self._run(code, mount_dir=mount_dir, timeout=timeout)
        lines = output.strip().splitlines()
        # Print non-JSON lines (diagnostic output from the script)
        for line in lines[:-1]:
            print(line)
        last_line = lines[-1] if lines else ""
        try:
            return json.loads(last_line)
        except json.JSONDecodeError as err:
            full = "\n".join(lines)
            raise RuntimeError(
                f"Script did not produce valid JSON result.\nFull output:\n{full}"
            ) from err

    def run_raw_script_streaming(self, script, on_line, mount_dir=None, timeout=60):
        """Run a raw script like ``run_raw_script``, handing over output as it comes.

        ``on_line(line)`` is called for every stdout line while the script
        runs (no trailing newline, "Local directory ..." lines excluded).
        The final JSON line is delivered too; the return value is its
        decoded content.  Raises RuntimeError on a non-zero exit, on a
        timeout (the process is killed) or when the last line is not JSON.
        If ``on_line`` raises, the process is killed and the exception
        propagates.

        Args:
            on_line: callback receiving each output line.
            mount_dir: optional local directory to mount on the board.
            timeout: seconds allowed for the whole run, silent or not.
        """
        cmd = self._command(self._raw_script_code(script), mount_dir)
        proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1
        )
        lines_queue = queue.Queue()
        stderr_parts = []

        def read_stdout():
            for raw in proc.stdout:
                lines_queue.put(raw.rstrip("\r\n"))
            lines_queue.put(None)

        def read_stderr():
            stderr_parts.append(proc.stderr.read())

        readers = [
            threading.Thread(target=read_stdout, daemon=True),
            threading.Thread(target=read_stderr, daemon=True),
        ]
        for reader in readers:
            reader.start()

        deadline = time.monotonic() + timeout
        collected = []

        def timed_out():
            proc.kill()
            proc.wait()
            out = "\n".join(collected) or "(no output)"
            return RuntimeError(f"mpremote timed out after {timeout}s.\nOutput so far:\n{out}")

        try:
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise timed_out()
                try:
                    line = lines_queue.get(timeout=remaining)
                except queue.Empty:
                    raise timed_out() from None
                if line is None:
                    break
                if line.startswith("Local directory "):
                    continue
                collected.append(line)
                on_line(line)
            try:
                returncode = proc.wait(timeout=max(deadline - time.monotonic(), 0))
            except subprocess.TimeoutExpired:
                raise timed_out() from None
        except BaseException:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            raise
        finally:
            for reader in readers:
                reader.join(timeout=1)

        if returncode != 0:
            parts = [p for p in ("".join(stderr_parts).strip(), "\n".join(collected)) if p]
            raise RuntimeError(f"mpremote failed: {chr(10).join(parts) or '(no output)'}")
        last_line = collected[-1] if collected else ""
        try:
            return json.loads(last_line)
        except json.JSONDecodeError as err:
            full = "\n".join(collected)
            raise RuntimeError(
                f"Script did not produce valid JSON result.\nFull output:\n{full}"
            ) from err

    def scan_bus(self, i2c_config):
        """Scan I2C bus and return list of addresses."""
        i2c_init = _i2c_init_code(i2c_config)
        code = f"import json\n{i2c_init}\nprint(json.dumps(i2c.scan()))"
        output = self._run(code)
        return json.loads(output)
