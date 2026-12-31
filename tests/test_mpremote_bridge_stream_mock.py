"""Tests for MpremoteBridge.run_raw_script_streaming with a fake subprocess."""

import io
import subprocess
import threading
import time

import pytest

from tests.runner.mpremote_bridge import MpremoteBridge


class FakeProcess:
    """Stands in for subprocess.Popen: scripted stdout lines and exit code."""

    instances = []

    def __init__(
        self,
        cmd,
        lines=(),
        returncode=0,
        err_text="",
        hang=False,
        endless=False,
        hang_wait=False,
        **kwargs,
    ):
        self.cmd = cmd
        self.kwargs = kwargs
        self.returncode = None
        self._final_code = returncode
        self._release = threading.Event()
        if not hang:
            self._release.set()
        self._lines = list(lines)
        self.killed = False
        self._endless = endless
        self._hang_wait = hang_wait
        self.stderr = io.StringIO(err_text)
        self.stdout = self
        FakeProcess.instances.append(self)

    # stdout interface: iterate lines, blocking while "hanging"
    def readline(self):
        if self._lines:
            return self._lines.pop(0) + "\n"
        if self._endless and not self.killed:
            time.sleep(0.001)
            return "tick\n"
        self._release.wait()
        return ""

    def __iter__(self):
        return iter(self.readline, "")

    def wait(self, timeout=None):
        if self._hang_wait and not self.killed:
            time.sleep(timeout or 0)
            raise subprocess.TimeoutExpired(self.cmd, timeout)
        self.returncode = -9 if self.killed else self._final_code
        return self.returncode

    def poll(self):
        return self.returncode

    def kill(self):
        self.killed = True
        self._release.set()


@pytest.fixture
def fake_popen(monkeypatch):
    FakeProcess.instances = []

    def install(**spec):
        monkeypatch.setattr(subprocess, "Popen", lambda cmd, **kw: FakeProcess(cmd, **spec, **kw))

    return install


def test_lines_reach_the_callback_in_order(fake_popen):
    fake_popen(lines=["SYNC a", "x", '{"ok": 1}'])
    seen = []
    MpremoteBridge("/dev/x").run_raw_script_streaming("result = 1", seen.append)
    # The final JSON line is delivered too (documented behaviour).
    assert seen == ["SYNC a", "x", '{"ok": 1}']


def test_local_directory_line_is_not_delivered(fake_popen, tmp_path):
    fake_popen(lines=[f"Local directory {tmp_path} is mounted at /remote", "x", "2"])
    seen = []
    MpremoteBridge("/dev/x").run_raw_script_streaming(
        "result = 2", seen.append, mount_dir=tmp_path
    )
    assert seen == ["x", "2"]


def test_command_matches_run_raw_script(fake_popen, tmp_path):
    fake_popen(lines=["1"])
    MpremoteBridge("/dev/x").run_raw_script_streaming(
        "result = 1", lambda line: None, mount_dir=tmp_path
    )
    cmd = FakeProcess.instances[0].cmd
    assert cmd[:4] == ["mpremote", "connect", "/dev/x", "soft-reset"]
    assert cmd[4:6] == ["mount", str(tmp_path)]
    assert cmd[6] == "exec"
    assert cmd[7] == "import json\nresult = 1\nprint(json.dumps(result))"


def test_every_command_starts_from_a_clean_interpreter():
    """mpremote 1.30 keeps modules and variables from one run to the next."""
    assert MpremoteBridge("/dev/x")._command("x = 1") == [
        "mpremote",
        "connect",
        "/dev/x",
        "soft-reset",
        "exec",
        "x = 1",
    ]
    assert MpremoteBridge()._command("x = 1") == ["mpremote", "soft-reset", "exec", "x = 1"]


def test_result_is_the_last_json_line(fake_popen):
    fake_popen(lines=["noise", '{"a": [1, 2]}'])
    result = MpremoteBridge().run_raw_script_streaming("result = 1", lambda line: None)
    assert result == {"a": [1, 2]}


def test_invalid_last_line_raises(fake_popen):
    fake_popen(lines=["not json"])
    with pytest.raises(RuntimeError, match="valid JSON"):
        MpremoteBridge().run_raw_script_streaming("result = 1", lambda line: None)


def test_non_zero_exit_raises(fake_popen):
    fake_popen(lines=["partial"], returncode=1, err_text="Traceback boom")
    with pytest.raises(RuntimeError) as err:
        MpremoteBridge().run_raw_script_streaming("result = 1", lambda line: None)
    assert "Traceback boom" in str(err.value)
    assert "partial" in str(err.value)


def test_timeout_kills_a_silent_process(fake_popen):
    fake_popen(lines=[], hang=True)
    with pytest.raises(RuntimeError, match="timed out"):
        MpremoteBridge().run_raw_script_streaming("result = 1", lambda line: None, timeout=0.2)
    assert FakeProcess.instances[0].killed


def test_callback_exception_kills_the_process(fake_popen):
    fake_popen(lines=["SYNC a", "more"], hang=True)

    def boom(line):
        raise ValueError("stop")

    with pytest.raises(ValueError, match="stop"):
        MpremoteBridge().run_raw_script_streaming("result = 1", boom)
    assert FakeProcess.instances[0].killed


def test_timeout_holds_while_the_script_keeps_printing(fake_popen):
    fake_popen(endless=True)
    start = time.monotonic()
    with pytest.raises(RuntimeError, match="timed out"):
        MpremoteBridge().run_raw_script_streaming(
            "result = 1", lambda line: time.sleep(0.05), timeout=0.3
        )
    assert time.monotonic() - start < 3
    assert FakeProcess.instances[0].killed


def test_timeout_holds_when_the_process_does_not_exit(fake_popen):
    fake_popen(lines=["1"], hang_wait=True)
    start = time.monotonic()
    with pytest.raises(RuntimeError, match="timed out"):
        MpremoteBridge().run_raw_script_streaming("result = 1", lambda line: None, timeout=0.3)
    assert time.monotonic() - start < 3
    assert FakeProcess.instances[0].killed
