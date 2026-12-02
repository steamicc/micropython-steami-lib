# Testing

This project provides a test framework supporting both **mock tests** (no hardware required) and **hardware tests** (using a STeaMi board).

All tests are executed using `pytest`.

## Installation

```bash
make setup
```

This installs all dependencies (ruff, pytest, pyyaml via pip + git hooks via npm).

## Running tests

All test commands are available via `make`. Run `make help` to see the full list.

### Run mock tests

```bash
make test-mock
```

Executes tests using simulated registers. No hardware is required.

### Run all hardware tests

```bash
make test-hardware
```

Runs all tests on a connected STeaMi board (default port: `/dev/ttyACM0`).

### Run board-only tests (buttons, LEDs, buzzer, screen)

```bash
make test-board
```

### Interactive check of the buttons (a human at the board)

`tests/interactive/steami_buttons.py` runs the scenario of the Arduino
integration test `test_steami_buttons` on a V1c: 17 steps of quick taps, long
presses and D-pad bursts, with a slow loop (300 ms, then 520 ms). Each step
shows its instruction in French on the screen, with a 3-2-1 countdown; the
counts go to the serial output, with a summary at the end. It mounts `lib/`,
so the `steami` and `mcp23009e` sources of the checkout are used instead of
the frozen ones. About eight minutes.

```bash
make test-interactive-buttons PORT=/dev/ttyACM0
make test-interactive-buttons PORT=/dev/ttyACM0 STEP=14   # one step alone
```

`tests/test_interactive_buttons_mock.py` runs the same script on the fakes
with a simulated tester, so it stays free of mistakes.

### Interactive check of the microphone (a human at the board)

`tests/interactive/steami_microphone.py` runs the hardware protocol of the
IMP34DT05 microphone on a V1c (spec 11.4, plus the stored offset of D4): start
and NVIC priority, silence, loud voice or claps, buzzer frequencies, conversion
load (diagnostic firmware only, skipped otherwise), a file written while
capturing, BLE with the screen and the buttons, `machine.freq()` and
`power_off()`, heap, stored offset, and the soft reset in two parts. Steps 3
and 7 need a person; the others a quiet room. The screen shows each
instruction in French, with a 3-2-1 countdown when the step asks for
something; each step ends with a `Step n: PASS` (or `FAIL`, `SKIP`) line. A
full run does steps 1 to 11 and ends with the microphone running; run
`STEP=12` right after it: the soft reset mpremote makes at the start of that
run is the one under test. About two minutes.

It runs on the `steami`, `im34dt05` and `steami_config` modules frozen in the
firmware: flash a firmware built from the code under test first. `MOUNT=1`
mounts `lib/` and runs the sources of the checkout instead; the board then
compiles them, and the heap left has no 28 800-byte block for the screen frame
(E31), so the instructions are on the serial output only.

```bash
make test-interactive-microphone PORT=/dev/ttyACM0            # steps 1 to 11
make test-interactive-microphone PORT=/dev/ttyACM0 STEP=12    # right after
make test-interactive-microphone PORT=/dev/ttyACM0 STEP=4     # one step alone
make test-interactive-microphone PORT=/dev/ttyACM0 MOUNT=1    # lib/ sources, no screen
```

`tests/test_interactive_microphone_mock.py` runs the same script on the fakes
with a simulated tester.

### Run sensor driver hardware tests (I2C devices)

```bash
make test-sensors
```

### Run tests for a specific driver

```bash
make test-wsen-hids
```

Per-scenario targets are generated automatically from `tests/scenarios/*.yaml`. Any YAML file added to that directory creates a corresponding `make test-<name>` target.

### Run all tests (mock + hardware)

```bash
make test-all
```

### Custom port

```bash
make test-hardware PORT=/dev/ttyACM1
```

### Board release

Some hardware tests only apply to one STeaMi release (see [Board release of a scenario](#board-release-of-a-scenario)). Before the first of them, the runner finds the release with `Steami.begin()` of `lib/steami`, run on the board with `lib/` mounted, and prints it (`[STeaMi] Board V1c (found by Steami.begin())`). The tests of the other releases are skipped with the reason, for example `needs a STeaMi V1a or V1b, this board is a V1c`.

When the board cannot tell its release, these tests are skipped. Give the release on the command line to skip the detection:

```bash
python -m pytest tests/ -v --port /dev/ttyACM0 -s -k hardware --release V1c
```

### DAPLink release

Some hardware tests need a recent DAPLink firmware (see [Minimum DAPLink release of a scenario](#minimum-daplink-release-of-a-scenario)). Before the first of them, the runner reads the firmware version with `DaplinkBridge.firmware_version()` of `lib/daplink_bridge`, run on the board with `lib/` mounted, and prints it (`[STeaMi] DAPLink release 2026-11-29.5 (found by firmware_version())`). The tests that need a later release are skipped with the reason, for example `needs DAPLink release 6 or later, this firmware is 2026-11-29.5`.

A firmware that does not report its version (`2026-11-25.3` and older, or a bridge that does not answer) skips all these tests. A local build of the firmware (release `0`, printed as `dev`) runs them all.

## Test reports

Test reports can be generated in Markdown format.

```bash
# Timestamped report
python -m pytest tests/ -v --port /dev/ttyACM0 --report auto

# Named report
python -m pytest tests/ -v --port /dev/ttyACM0 --report v1.0-validation
```

Reports are saved in the `reports/` directory and include:

* A global summary
* A detailed report per driver


## Adding tests for a new driver

Create a YAML scenario file in `tests/scenarios/<driver>.yaml`:

Each scenario describes:

* Initial register state
* Actions performed
* Expected results

Example structure:

```yaml
driver: wsen-hids
module_name: wsen_hids
driver_class: WSEN_HIDS
i2c_address: 0x5F

i2c:
  id: 1

mock_registers:
  0x0F: 0xBC

tests:
  - name: "Verify device ID"
    action: read_register
    register: 0x0F
    expect: 0xBC
    mode: [mock, hardware]

  - name: "Temperature in plausible range"
    action: call
    method: temperature
    expect_range: [10.0, 45.0]
    mode: [hardware]
```

The test runner automatically discovers new YAML files.

### Board release of a scenario

A scenario whose chip is not on every release lists the releases it applies to with `releases`, using the names of `steami.Release` (`V1a`, `V1b`, `V1c`). The field may also be set on one test, and then replaces the value of the scenario:

```yaml
# tests/scenarios/apds9960.yaml: the APDS-9960 is not on the V1c
driver: apds9960
releases: [V1a, V1b]

# tests/scenarios/board_i2c_scan.yaml: one test per release
tests:
  - name: "BME280 chip ID (0x76)"
    releases: [V1c]
    ...
```

Only hardware tests are filtered; mock tests always run. Probing cannot tell a V1a from a V1b, so a board found as `V1a/V1b` runs only the tests that list both `V1a` and `V1b`, the checks common to both releases (Arduino `Steami.release()` gives `V1AB` the same checks). A test listing only `V1a` or only `V1b` runs on that release when it is detected from the board config, or forced with `--release V1a` or `--release V1b`. A scenario or test without `releases` runs on every board. `tests/test_scenario_release_mock.py` checks that every `releases` value is a known release.

### Minimum DAPLink release of a scenario

A scenario that uses a command of the DAPLink firmware that older firmwares do not have names the first release it needs with `min_daplink_release`. The value is the number `N` of the release name `YYYY-MM-DD.N` of [steamicc/DAPLink](https://github.com/steamicc/DAPLink/releases), an integer of 1 or more: `N` grows with every release, whatever the day, so it is enough to compare releases. As with `releases`, the field may also be set on one test, and then replaces the value of the scenario:

```yaml
# tests/scenarios/daplink_bridge.yaml: release 5 (2026-11-29.5) is the first one with GET_VERSION
tests:
  - name: "Firmware release name matches the version"
    min_daplink_release: 5
    ...
```

Only hardware tests are filtered; mock tests always run. A hardware test with `min_daplink_release` runs when `firmware_version()` gives a release of `N` or more, or release `0` (a local build). It is skipped when the release is lower, or when the firmware does not report its version (`None`). The version is read once per session, only when a test needs it. A scenario or test without `min_daplink_release` runs with every firmware. `tests/test_scenario_daplink_release_mock.py` checks that every `min_daplink_release` value is valid.

Do not use it for the config zone: some firmwares (`2026-11-25`, `2026-11-25.3`) have the zone but no version command, and would skip the test. `DaplinkBridge.has_config_zone()` tells whether the zone is there.

### Naming convention

The Makefile generates a `make test-<name>` target for each YAML scenario. The target name comes from:

- **Driver scenarios**: the `driver` field in the YAML (e.g. `driver: wsen-hids` → `make test-wsen-hids`)
- **Board scenarios**: the filename stem (e.g. `board_buttons.yaml` → `make test-board_buttons`)

**Important**: for board scenarios (`type: board`), the `name` field in the YAML **must match the filename** (without `.yaml`). If they diverge, `make test-<name>` will not find any tests. For driver scenarios, the `driver` field is used and the filename can differ (e.g. `wsen_hids.yaml` with `driver: wsen-hids` works correctly).

### Requirements

* Provide at least **mock tests** for every driver
* Add **hardware tests** when possible
* Ensure all tests pass before submitting a Pull Request
