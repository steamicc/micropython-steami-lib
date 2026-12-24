from steami.const import (
    ADDRESS,
    CHIPS,
    DRIVERS,
    E_UNKNOWN_BOARD,
    E_UNKNOWN_REVISION,
    INSTALLABLE,
    PROBES,
    Chip,
    Function,
    Origin,
    Release,
    Status,
    decode_revision,
    route,
)

_WHO = "SteamiBoard"

_UNKNOWN_BOARD = (
    "cannot tell which STeaMi this is: no V1a/V1b or V1c sensor answered. "
    'Call Steami.begin("V1c") (or "V1b", "V1a") at the start of the program.'
)
_UNKNOWN_REVISION = (
    "unknown board revision {} in the board config. Update the STeaMi library; "
    "the board is detected from its sensors instead."
)

_FUNCTIONS = tuple(getattr(Function, n) for n in dir(Function) if not n.startswith("_"))
_FORCEABLE = (Release.V1A, Release.V1B, Release.V1C)


def _imp34dt05():
    # A driver of the one C module of the microphone, which every driver
    # shares: it stops the module even when the board lost its driver.
    from im34dt05 import IMP34DT05

    return IMP34DT05()


class _Board(object):
    """The STeaMi board: release detection, shared bus and messages.

    Use the shared instance ``Steami``. Creating it touches no hardware.
    """

    def __init__(self) -> None:
        self.end()

    def end(self) -> None:
        """Stop the microphone, then forget the release, drivers and messages already sent."""
        # The C module of the microphone keeps running on its own (or keeps
        # its buffers after a failed restart, cached as None): stop it.
        drivers = getattr(self, "_drivers", {})
        if Chip.IMP34DT05 in drivers:
            mic = drivers[Chip.IMP34DT05] or _imp34dt05()
            mic.end()
            # Its settings outlive the board: forget the calibration offset
            # with the other calibrations, as Arduino does.
            if Chip.IMP34DT05 in self._calibration_applied:
                mic.set_level_offset(0)
        self._i2c = None
        self._bridge = None
        self._flash = None
        self._config = None
        self._config_tried = False
        self._detected = False
        self._release = Release.UNKNOWN
        self._origin = Origin.NONE
        self._revision = None
        self._config_without_revision = False  # a zone was read, with no "rev"
        self._probed_chip = None
        self._drivers = {}  # chip -> driver, or None when it did not answer
        self._not_installed = []  # chips whose driver is not on the board
        self._display = None
        self._display_chip = None
        self._display_status = Status.NOT_STARTED
        self._calibration_tried = []
        self._calibration_applied = []
        self._banner_delivered = False
        self._reported = []
        self._last_error = ""
        self._logger = print

    # --------------------------------------------------
    # Messages
    # --------------------------------------------------

    def set_logger(self, fn: "LogCallback | None") -> None:
        """Send messages to fn(line), or nowhere with None. Default: print."""
        self._logger = fn

    def last_error(self) -> str:
        """Return the last message, even when it was not printed."""
        return self._last_error

    def report(self, who: str, code: str, detail: str) -> None:
        """Report "[STeaMi] <who>: <detail> (<code>)", once per (who, code)."""
        line = "[STeaMi] {}: {} ({})".format(who, detail, code)
        self._last_error = line
        key = (who, code)
        if key in self._reported:
            return
        self._reported.append(key)
        self._deliver(line)

    def _deliver(self, line):
        if self._logger is not None:
            self._logger(line)

    # --------------------------------------------------
    # Shared resources
    # --------------------------------------------------

    def i2c(self) -> "I2C":
        """Return the internal I2C bus, created on first call."""
        if self._i2c is None:
            from machine import I2C

            # Longer than the 500 ms after which the DAPLink chip answers one
            # 0xFF: a read given up earlier can leave the bus stuck. The default
            # (50 ms) is too short once the USB file grows. This protects the
            # 1-byte reads (status, error), so writing and erasing the file.
            self._i2c = I2C("I2CINT", timeout=600_000)
        return self._i2c

    def config(self) -> "SteamiConfig | None":
        """Return the SteamiConfig of the board, or None without a config zone."""
        self._load_config()
        return self._config

    def _load_config(self):
        if self._config_tried:
            return
        self._config_tried = True
        try:
            if self._bridge is None:
                from daplink_bridge.device import DaplinkBridge

                self._bridge = DaplinkBridge(self.i2c())
            # Older DAPLink firmwares lock up on config commands: probe first.
            if not self._bridge.has_config_zone():
                return
            from steami_config.device import SteamiConfig

            config = SteamiConfig(self._bridge)
            config.load()
            _ = config.board_revision  # fails here if the JSON is not an object
            self._config = config
        except Exception:
            # No bridge or a bad config: the board is detected by probing.
            self._config = None

    # --------------------------------------------------
    # Chips
    # --------------------------------------------------

    def claim(self, chip: "ChipName") -> "StatusName":
        """Create the shared driver of a chip once; return Status.OK or NOT_RESPONDING.

        The answer is kept: a chip that did not answer is not tried again
        before end().
        """
        if chip not in DRIVERS:
            return Status.NOT_RESPONDING
        if chip not in self._drivers:
            self.begin()
            self._drivers[chip] = self._build(chip)
        return Status.OK if self._drivers[chip] is not None else Status.NOT_RESPONDING

    def _build(self, chip):
        module, name = DRIVERS[chip]
        try:
            imported = __import__(module)
        except ImportError:
            if chip not in INSTALLABLE:
                raise
            self._not_installed.append(chip)  # the Handle reports it (E21)
            return None
        try:
            cls = getattr(imported, name)
            if chip == Chip.MCP23009E:
                from machine import Pin

                driver = cls(self.i2c(), ADDRESS[chip], Pin("RST_EXPANDER", Pin.OUT))
                # Its constructor makes no transfer: probe the address (ACK).
                self.i2c().writeto(ADDRESS[chip], b"")
                return driver
            if chip == Chip.DAPLINK:
                # The bridge of the config zone when it was built first: one
                # driver for both. Its constructor makes no transfer.
                if self._bridge is None:
                    self._bridge = cls(self.i2c())
                from daplink_bridge.const import DAPLINK_BRIDGE_WHO_AM_I_VAL

                ok = self._bridge.device_id() == DAPLINK_BRIDGE_WHO_AM_I_VAL
                return self._bridge if ok else None
            if chip == Chip.IMP34DT05:
                # The config zone first (about 0.5 s through the bridge): read
                # while the stream runs, it overflows the 64 ms ring, and
                # calibrate() reads it otherwise when the release is forced.
                self._load_config()
                # No bus: begin() is the probe (False when no PDM stream comes back).
                driver = cls()
                return driver if driver.begin() else None
            return cls(self.i2c())
        except (MemoryError, ImportError):
            raise
        except Exception:
            # Each driver raises its own exception (or OSError) when the chip is absent.
            return None

    def _driver(self, chip):
        self.claim(chip)
        return self._drivers[chip]

    def bme280(self) -> "BME280 | None":
        return self._driver(Chip.BME280)

    def wsen_hids(self) -> "WSEN_HIDS | None":
        return self._driver(Chip.WSEN_HIDS)

    def wsen_pads(self) -> "WSEN_PADS | None":
        return self._driver(Chip.WSEN_PADS)

    def apds9960(self) -> "uAPDS9960 | None":
        return self._driver(Chip.APDS9960)

    def vl53l1x(self) -> "VL53L1X | None":
        return self._driver(Chip.VL53L1X)

    def ism330dl(self) -> "ISM330DL | None":
        return self._driver(Chip.ISM330DL)

    def lis2mdl(self) -> "LIS2MDL | None":
        return self._driver(Chip.LIS2MDL)

    def bq27441(self) -> "BQ27441 | None":
        return self._driver(Chip.BQ27441)

    def mcp23009e(self) -> "MCP23009E | None":
        return self._driver(Chip.MCP23009E)

    def daplink_bridge(self) -> "DaplinkBridge | None":
        """Return the shared DaplinkBridge, or None when it does not answer.

        The same driver reads the config zone.
        """
        return self._driver(Chip.DAPLINK)

    def daplink_flash(self) -> "DaplinkFlash | None":
        """Return the shared DaplinkFlash (the file of the USB drive), or None.

        None when the DAPLink bridge does not answer.
        """
        bridge = self.daplink_bridge()
        if bridge is None:
            return None
        if self._flash is None:
            from daplink_flash import DaplinkFlash

            self._flash = DaplinkFlash(bridge)
        return self._flash

    def imp34dt05(self) -> "IMP34DT05 | None":
        """Return the started microphone driver, or None when no sound comes in.

        Starts the driver again when it was stopped (Microphone.end(), its
        power_off()). A microphone that did not answer is not tried again
        before end() (or an explicit Microphone.begin()).
        """
        driver = self._driver(Chip.IMP34DT05)
        if driver is not None and not driver.is_running() and not driver.begin():
            self._drivers[Chip.IMP34DT05] = None
            driver = None
        if driver is not None:
            self.calibrate(Chip.IMP34DT05)
        return driver

    def display(self) -> "GC9A01Display | SSD1327Display | None":
        """Return the shared screen adapter of steami_screen, or None.

        Built on first call: SSD1327 on V1a/V1b, GC9A01 on V1c. None on an
        unknown release, or when the frame does not fit in RAM (tried again
        on the next call). Once built, it is kept until end().
        """
        if self._display is None:
            self._display = self._build_display()
        return self._display

    def _build_display(self):
        chips = route(self.release(), Function.SCREEN)
        chip = self._display_chip = chips[0] if chips else None
        if chip is None:
            return None
        from machine import SPI, Pin

        spi = SPI(1)
        dc = Pin("DATA_COMMAND_DISPLAY")
        cs = Pin("CS_DISPLAY")
        rst = Pin("RST_DISPLAY")
        if chip == Chip.GC9A01:
            from gc9a01 import GC9A01 as cls
            from steami_screen import GC9A01Display as adapter

            args = (spi, dc, cs, rst)
        else:
            from ssd1327 import WS_OLED_128X128_SPI as cls
            from steami_screen import SSD1327Display as adapter

            args = (spi, dc, rst, cs)
        # The constructor allocates the frame in one block (the SSD1327 also
        # starts its panel). Only this MemoryError is caught: the Screen
        # reports E31 and draws nothing. Any other one propagates.
        try:
            raw = cls(*args)
        except MemoryError:
            self._display_status = Status.NO_MEMORY
            return None
        if chip == Chip.GC9A01:
            raw.init()
        display = adapter(raw)
        self._display_status = Status.OK
        return display

    def has(self, function: "FunctionName") -> bool:
        """Return True when this release has a chip for the function."""
        return len(route(self.release(), function)) > 0

    # --------------------------------------------------
    # Calibration
    # --------------------------------------------------

    def calibrated(self, chip: "ChipName") -> bool:
        """Return True when a stored calibration was applied to the chip."""
        return chip in self._calibration_applied

    def calibrate(self, chip: "ChipName") -> bool:
        """Apply the stored calibration to a chip, once. Return True if applied."""
        if self.claim(chip) != Status.OK:
            return False
        if chip in self._calibration_tried:
            return self.calibrated(chip)
        self._calibration_tried.append(chip)  # a failing config read is not retried
        if chip not in (
            Chip.BME280,
            Chip.WSEN_HIDS,
            Chip.WSEN_PADS,
            Chip.ISM330DL,
            Chip.LIS2MDL,
            Chip.IMP34DT05,
        ):
            return False
        config = self.config()
        if config is None:
            return False
        driver = self._drivers[chip]
        try:
            applied = self._apply(config, chip, driver)
        except Exception:
            applied = False  # a malformed calibration entry
        if applied:
            self._calibration_applied.append(chip)
        return applied

    def _set_calibrated(self, chip):
        # A calibration just written to the config zone is in the driver.
        if chip not in self._calibration_tried:
            self._calibration_tried.append(chip)
        if chip not in self._calibration_applied:
            self._calibration_applied.append(chip)

    @staticmethod
    def _apply(config, chip, driver):
        if chip == Chip.ISM330DL:
            if config.get_accelerometer_calibration() is None:
                return False
            config.apply_accelerometer_calibration(driver)
        elif chip == Chip.LIS2MDL:
            if config.get_magnetometer_calibration() is None:
                return False
            config.apply_magnetometer_calibration(driver)
        elif chip == Chip.IMP34DT05:
            return config.apply_microphone_calibration(driver)
        else:
            name = type(driver).__name__.lower()
            cal = config.get_temperature_calibration(name)
            if chip == Chip.WSEN_HIDS and (
                cal is None or (cal["gain"] == 1.0 and cal["offset"] == 0.0)
            ):
                # Older versions of the steami_config tool stored the real
                # calibration under "hts" (through the removed HTS221 driver,
                # same chip at 0x5F); "hid" is the identity Arduino reads.
                legacy = config.get_temperature_calibration("hts221")
                if legacy is not None:
                    cal = legacy
            if cal is None:
                return False
            driver._temp_gain = cal["gain"]
            driver._temp_offset = cal["offset"]
        return True

    # --------------------------------------------------
    # Diagnostics
    # --------------------------------------------------

    def print_info(self) -> None:
        """Send the board line, one line per chip of this release, then the screen.

        The screen line is "<chip> screen <state>", as in Arduino: "not
        started" before the first Steami.display() (print_info() starts
        nothing), "OK", or "no memory". No screen line on an unknown release.
        """
        self.begin()
        if not self._banner_delivered:
            self._log_banner()
        for chip in CHIPS:
            if not any(chip in route(self._release, f) for f in _FUNCTIONS):
                continue
            if chip not in self._drivers:
                state = "not tried"
            elif self._drivers[chip] is None:
                state = "not responding"
            else:
                state = "OK"
            self._deliver(
                "{} 0x{:02X} {}{}".format(
                    chip, ADDRESS[chip], state, ", calibrated" if self.calibrated(chip) else ""
                )
            )
        screens = route(self._release, Function.SCREEN)
        if screens:
            status = self._display_status
            self._deliver(
                "{} screen {}".format(screens[0], "OK" if status == Status.OK else status)
            )

    # --------------------------------------------------
    # Release
    # --------------------------------------------------

    def begin(self, release: "ForcedRelease | None" = None) -> "ReleaseName":
        """Detect the release once and return it.

        With "V1a", "V1b" or "V1c", skip detection (no I2C traffic); this
        overrides a release already found. Without it, detection runs once.
        """
        if release == Release.UNKNOWN:
            release = None
        if release is not None and release not in _FORCEABLE:
            raise ValueError("release must be V1a, V1b or V1c")
        if release is not None:
            changed = not self._detected or self._release != release
            changed = changed or self._origin != Origin.FORCED
            self._detected = True
            self._release = release
            self._origin = Origin.FORCED
            if changed:
                self._log_banner()
            return self._release
        if self._detected:
            return self._release
        self._detected = True
        if not self._detect_from_config() and not self._detect_by_probe():
            self._release = Release.UNKNOWN
            self._origin = Origin.NONE
            self.report(_WHO, E_UNKNOWN_BOARD, _UNKNOWN_BOARD)
        self._log_banner()
        return self._release

    def release(self) -> "ReleaseName":
        """Return the release (Release.*), detecting it on first use."""
        return self.begin()

    def release_name(self) -> str:
        """Return the release as a text, "unknown" when not found."""
        return self.release() or "unknown"

    def origin(self) -> "OriginName":
        """Return how the release was found (Origin.*)."""
        self.begin()
        return self._origin

    def revision(self) -> int | None:
        """Return the revision code read from the board config, or None."""
        self.begin()
        return self._revision

    def is_prototype(self) -> bool:
        """Return True when the board config says this is a prototype."""
        self.begin()
        info = decode_revision(self._revision)
        return info is not None and info[1]

    def schematic_index(self) -> int | None:
        """Return the units digit of a valid revision (0 is a prototype), or None."""
        self.begin()
        return None if decode_revision(self._revision) is None else self._revision % 10

    def is_v1c(self) -> bool:
        return self.release() == Release.V1C

    def is_v1ab(self) -> bool:
        return self.release() in (Release.V1A, Release.V1B, Release.V1AB)

    def _detect_from_config(self):
        config = self.config()
        if config is None:
            return False
        rev = config.board_revision
        if rev is None:
            # No revision written: probe, without a message; the banner says it.
            self._config_without_revision = True
            return False
        self._revision = rev
        info = decode_revision(rev)
        if info is None:
            self.report(_WHO, E_UNKNOWN_REVISION, _UNKNOWN_REVISION.format(rev))
            return False
        self._release = info[0]
        self._origin = Origin.CONFIG
        return True

    def _detect_by_probe(self):
        for chip, reg, ids, release in PROBES:
            try:
                data = self.i2c().readfrom_mem(ADDRESS[chip], reg, 1)
            except OSError:
                continue
            if len(data) == 1 and data[0] in ids:
                self._release = release
                self._origin = Origin.PROBE
                self._probed_chip = chip
                return True
        return False

    def _log_banner(self):
        name = self._release or "unknown"
        origin = self._origin
        if origin == Origin.FORCED:
            text = "forced by Steami.begin()"
        elif origin == Origin.CONFIG:
            text = "read from the board config, revision {}{}".format(
                self._revision, ", prototype" if decode_revision(self._revision)[1] else ""
            )
        elif origin == Origin.PROBE:
            text = "detected: {} at 0x{:02X}".format(self._probed_chip, ADDRESS[self._probed_chip])
        else:
            text = "nothing detected"
        if origin in (Origin.PROBE, Origin.NONE) and self._config_without_revision:
            # Tells an empty zone from a board without one (the same probe otherwise).
            text += ", no revision in the board config"
        self._banner_delivered = self._logger is not None
        self._deliver("[STeaMi] Board {} ({})".format(name, text))


Steami = _Board()
