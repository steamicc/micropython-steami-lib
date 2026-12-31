# Contributing

This repository provides MicroPython drivers for the STeaMi board.
The goal is to maintain a consistent, reliable, and maintainable codebase across all drivers.

## Driver structure

Each driver must follow this layout:

```
lib/<component>/
├── README.md
├── manifest.py
├── package.json
├── <module_name>/
│   ├── __init__.py
│   ├── const.py
│   └── device.py
└── examples/
    └── *.py
```

### Requirements

* The directory name must match the driver name (e.g. `mcp23009e`, `wsen-hids`)
* The main class must be exposed in `__init__.py`
* Drivers must be self-contained (no cross-driver dependencies)
* `package.json` lists the files that `mip` installs, and the drivers they need (`deps`): copy the one of another driver.
* `manifest.py` and `package.json` have the version `0.0.1` in a new driver; the next release writes the version of the library there, as in every other driver.
* Every driver is automatically checked against the upstream firmware manifest by `tests/test_frozen_manifest.py`. If a driver is intentionally **not** frozen (experimental, not yet integrated, etc.), add a `lib/<driver>/.not-frozen` marker file (it may be empty; optionally include a one-line reason) — the test will skip it and display the reason if present.

### Driver README

Every `lib/<driver>/README.md` uses the same sections, in this order. It is
the order of the driver READMEs of
[arduino-steami-lib](https://github.com/steamicc/arduino-steami-lib/blob/main/CONTRIBUTING.md#driver-readme),
so that a section has the same name and place in both libraries
([`lib/ism330dl/README.md`](lib/ism330dl/README.md) is a good model):

1. `# <Chip> MicroPython Driver`, the only level-1 title, and a short
   description.
2. `## Features` (optional): what the driver supports, as a list.
3. `## Hardware`: the chip, its bus and I2C address, and the STeaMi releases
   (V1a, V1b, V1c) that carry it. Details go in `###` subsections
   (`### I2C address`, wiring, ...). A package with no chip of its own
   (`steami`, `steami_config`, `daplink_flash`) has `## Dependencies` here
   instead.
4. `## Quick start`: a short program.
5. `## Examples`: the examples of `examples/` and how to run them.
6. `## API`: one `###` subsection per group of methods.
7. Sections specific to the driver (calibration notes, limitations, JSON
   format, ...), as `##` sections.
8. `## Testing`, then `## References`, when the README has them.

## Coding conventions

- **Constants**: use the `from micropython import const` wrapper. `const.py` holds the public ones, which a program can need: I2C addresses, data rates, ranges, gains, etc. A constant that only the driver uses (register address, bit mask, delay) goes in the module that uses it, with an underscore: `_REG_STATUS = const(0xF3)`. The compiler then puts its value in the code and drops its name, so it takes no room in the firmware, whose flash is nearly full. In `const.py`, or without the underscore, its name and its value stay in the flash. The underscore only works inside one module: another file cannot import such a constant.
- **Imports**: explicit imports only (`from <module>.const import NAME1, NAME2`). Wildcard `import *` is not allowed.
- **Naming**: `snake_case` for all methods and variables. Enforced by ruff (N802, N803, N806).
- **Class inheritance**: `class Foo(object):` is the existing convention.
- **Time**: use `from time import sleep_ms` (not `utime`, not `sleep()` with float seconds).
- **Exceptions**: use `except Exception:` instead of bare `except:`. Enforced by ruff (E722).
- **No debug `print()`** in production driver code. Enforced by ruff (T20, examples and tests excluded).
- **`@micropython.native`**: do **not** use in driver code (`device.py`) — methods are dominated by I2C/SPI bus time, so native compilation gains nothing and reduces debuggability. In **examples**, it may be used on rendering hot-paths (tight pixel loops, math-heavy drawing functions) where a measurable speedup is expected. Do not apply it to functions with only a few comparisons or I/O calls. Note: the native emitter does not support generators, closures, or `with` statements.

## Driver API conventions

- **Constructor signature**: `def __init__(self, i2c, ..., address=DEFAULT_ADDR)` — first parameter is always `i2c` (not `bus`), address uses keyword argument with a default from `const.py`.
- **Attributes**: `self.i2c` for the I2C bus, `self.address` for the device address (not `self.bus`, `self.addr`).
- **I2C helpers**: use private snake_case methods `_read_reg()`, `_write_reg()` for register access.
- **Device identification**: `device_id()` — returns the device/WHO_AM_I register value. All I2C drivers with an ID register must implement this method.
- **Reset methods**: `reset()` for hardware reset (pin toggle), `soft_reset()` for software reset (register write), `reboot()` for memory reboot (reload trimming).
- **Power methods**: `power_on()` / `power_off()`. All drivers must implement both.
- **Status methods**: `_status()` returns the raw status register as an int (private), `data_ready()` returns True when all channels have new data, `<measurement>_ready()` for per-channel readiness (e.g. `temperature_ready()`, `pressure_ready()`).
- **Measurement methods**: bare noun without unit suffix only for `temperature()` (°C) and `humidity()` (%RH). All others include the unit: `pressure_hpa()`, `distance_mm()`, `voltage_mv()`, `acceleration_g()`, etc. `read()` for combined reading returning a tuple, `<measurement>_raw()` for raw register values.
- **Mode methods**: `set_continuous(odr)` to start continuous measurements, `trigger_one_shot()` for a single conversion, `read_one_shot()` for trigger + wait + return data.
- **Driver errors**: a chip that does not answer, answers with a wrong ID or does not finish a conversion in time raises an `OSError`. A driver with its own classes puts them in `exceptions.py` under one base class named after the driver, which derives from `OSError`: `class BME280Error(OSError):`, then `class BME280NotFound(BME280Error):`. Simple code catches every hardware error with `except OSError`; precise code catches the driver class. Timeouts follow the same rule (`OSError` or a subclass of the driver base class, never a class of its own outside `OSError`). An invalid argument raises `ValueError` (`ISM330DLConfigError` stays under `ISM330DLError` for compatibility). Call `super().__init__(message)` in a custom `__init__`: MicroPython has no `Exception.__init__` or `OSError.__init__` attribute.

## Type annotations

Every public function and method of `lib/` has a type on each parameter and on its result, `-> None` and `__init__` included. `tests/test_types_mock.py` fails on a function without types. The online editor gets them from the [API file](#releasing) of each release, so a type must be true: read the code, and include `None` and the values that mean "nothing" (`nan` is a `float`).

```python
def off(self, color: "LedColor | None" = None) -> None:
def direction(self) -> "CompassDirection":
def hsv(self) -> tuple[float, float, float]:
```

- **Builtin types** are written as they are: `int`, `float | None`, `list[str]`, `tuple[int, int]`.
- **Any other name goes in quotes, the whole annotation with it**, even for a class of the same file. Without quotes, CPython before 3.14 fails at import, and the CI, which runs a newer Python, does not see it.
- **No `typing` import in `lib/`**: it does not exist on the board. MicroPython drops the annotations when it compiles, so they cost nothing in the firmware.
- **Names of the library's own types** (`LedColor`, `Position`, a mode, a range...) are declared in one place, [`typings/__builtins__.pyi`](typings/__builtins__.pyi), which stays off the board, and in the `builtins` list of ruff in `pyproject.toml`. Declare one for each closed list of values, with the names of the constants, the most useful first: the editor offers them in this order. `make api` fails on a name that does not exist.
- **The MicroPython modules** (`time`, `machine`...) have their types in the table `TYPES` of `scripts/micropython_api.py`, read in the C sources of the firmware; the modes of `machine` (`PinMode`) are declared in the same `.pyi` file.
- **Never change the annotations of a `@micropython.viper` function**: there they are instructions to the compiler, and they change the machine code.
- A signature keeps its number of lines: the line numbers are in the compiled file.

## Linting

`make lint` checks the rules and the formatting (`ruff format`), which also covers the Python blocks of the Markdown files:

```bash
make lint
```

To automatically fix issues and format the code:

```bash
make lint-fix
```

### Active ruff rules

The full configuration is in `pyproject.toml` (`[tool.ruff.lint]` section). The table below highlights the most impactful rule groups; additional groups (ASYNC, DTZ, EXE, G, ICN, INT, ISC, PGH, PIE, PYI, RSE, T10, TC, YTT) are also enabled — refer to `pyproject.toml` for the complete list.

| Group | Description |
|-------|-------------|
| A | Prevent shadowing Python builtins |
| B | Flake8-bugbear: common bug patterns |
| C4 / C90 | Comprehension style / McCabe cyclomatic complexity |
| E / W | Pycodestyle errors and warnings |
| F | Pyflakes (unused imports, undefined names, etc.) |
| I | Import sorting (isort) |
| N802, N803, N806 | PEP 8 naming: functions, arguments, and variables must be `snake_case` |
| PL | Pylint (complexity thresholds: max-branches=25, max-statements=65, max-args=10) |
| PERF | Perflint: performance anti-patterns |
| S110 | Flake8-bandit: no silent `try/except: pass` |
| SIM | Flake8-simplify: code simplification suggestions |
| T20 | No `print()` in production code (excluded for examples and tests) |
| RUF | Ruff-specific rules |

### Explicit preview rules

Some pycodestyle rules are in ruff's preview tier and must be enabled individually (because `explicit-preview-rules = true`). These catch formatting issues that were previously missed in PRs:

| Rule | Description |
|------|-------------|
| E203 | Whitespace before `:`, `;`, or `,` (catches `else :`) |
| E225 | Missing whitespace around operator |
| E231 | Missing whitespace after `,` |
| E261 | At least two spaces before inline comment |
| E262 | Inline comment must start with `# ` |
| E265 | Block comment must start with `# ` |
| E275 | Missing whitespace after keyword (catches `if(...)`) |
| E301 | Blank line between methods |
| E302 | Expected 2 blank lines before function/class definition |
| E303 | Too many blank lines |
| E305 | Expected 2 blank lines after function/class definition |
| W391 | Too many newlines at end of file |

### MicroPython-specific exceptions

Some rules are ignored because MicroPython does not support the corresponding Python features:

| Ignored rule | Reason |
|--------------|--------|
| B905 | `zip(strict=)` is not available in MicroPython |
| ISC003 | MicroPython does not support implicit concatenation of f-strings |
| PIE810 | MicroPython does not support passing tuples to `.startswith()` / `.endswith()` |
| SIM101 | `isinstance()` with merged tuple arguments is unreliable in MicroPython |
| SIM105 | `contextlib.suppress` is not available in MicroPython |

## Commit messages

Commit messages follow the [Conventional Commits](https://www.conventionalcommits.org/) format, enforced by commitlint via a git hook:

```
<type>[(<scope>)]: <Description starting with a capital letter ending with a period.>
```

**Types**: `feat`, `fix`, `docs`, `style`, `refactor`, `test`, `ci`, `build`, `chore`, `perf`, `revert`, `tooling`

**Scopes** (optional but enforced): if provided, the scope **must** be one of the allowed values. The scope is recommended for driver-specific changes but can be omitted for cross-cutting changes.

- Driver scopes: `apds9960`, `bme280`, `bq27441`, `daplink_bridge`, `daplink_flash`, `gc9a01`, `im34dt05`, `ism330dl`, `lis2mdl`, `mcp23009e`, `scd4x`, `ssd1327`, `steami_config`, `vl53l1x`, `wsen-hids`, `wsen-pads`, `steami_screen`
- Example scopes: `ble` (the BLE examples of `lib/ble`, which is not a driver)
- Domain scopes: `ci`, `docs`, `style`, `tests`, `tooling`

### Examples

```
fix(wsen-hids): Fix missing self parameter in set_average method.
feat(ism330dl): Add driver support for temperature reading.
fix(wsen-pads): Correct pressure conversion formula.
docs: Update README driver table.
test(mcp23009e): Add mock scenarios for mcp23009e driver.
```

## Prerequisites

For local development (without dev container):

* Python 3.10+
* Node.js 22+ (for husky, commitlint, lint-staged); semantic-release itself needs Node.js 26.13+ (the release workflow uses 26.15.0)
* `arm-none-eabi-gcc` toolchain (for `make micropython-firmware`; `make daplink-firmware` ignores the system toolchain and downloads its own pinned 10.3-2021.10 build)
* `ccache` and `ninja-build` (for `make daplink-firmware`)
* For `make daplink-firmware`: Linux x86_64, Linux aarch64, or Intel macOS only (the pinned toolchain is not published for Apple Silicon or Windows — use the dev container on those platforms)
* `pyocd` (for `make micropython-deploy`, installed via `pip install -e ".[flash]"`)
* OpenOCD (optional, for `make micropython-deploy-openocd`)
* `mpremote` (installed via `pip install -e ".[test]"`)
* GitHub CLI (`gh`)

Then run `make setup` to install all dependencies and git hooks. This creates a `.venv` with ruff, pytest, mpremote, and MicroPython type stubs for Pylance.

## Dev Container

A dev container is available for VS Code (local Docker only, not GitHub Codespaces). It includes all prerequisites out of the box: Python 3.10, Node.js 22, ruff, pytest, mpremote, pyOCD, arm-none-eabi-gcc, OpenOCD, ccache, ninja-build, and the GitHub CLI.

1. Open the repository in VS Code
2. When prompted, click **Reopen in Container** (or use the command palette: *Dev Containers: Reopen in Container*)
3. The container runs `make setup` automatically on creation

The container also provides:

* **zsh + oh-my-zsh** as default shell with persistent shell history
* **Pylance** configured with MicroPython STM32 stubs via `[tool.pyright]` in `pyproject.toml` (no false `import machine` errors)
* **Serial Monitor** extension for board communication
* **USB passthrough** for mpremote, pyOCD, OpenOCD, and MicroPython firmware flashing (the container runs in privileged mode with `/dev/bus/usb` mounted)
* **udev rules** for the DAPLink interface (auto-started on container creation)

Note: GitHub Codespaces is not supported because the container requires privileged mode and USB device access for board communication.

## Workflow

1. Set up your environment: open in the dev container, or run `make setup` locally
2. Create a branch from main (format: `feat/`, `fix/`, `docs/`, `tooling/`, `ci/`, `test/`, `style/`, `chore/`, `refactor/`, followed by a lowercase kebab-case description, e.g. `fix/wsen-pads-pressure`; the pre-commit hook and the `check-commits` workflow reject other names)
3. Write your code, with its [types](#type-annotations), and add tests in `tests/scenarios/<driver>.yaml`
4. Run `make ci` to verify everything passes (lint + tests + examples)
5. Commit — the git hooks will automatically check your commit message and run ruff on staged files
6. Push your branch and open a Pull Request

If git hooks fail because `node_modules/` is missing (for example on a fresh clone or after `make deepclean`), run `make setup` or `npm install` before committing.

### Line endings

The repository enforces **LF line endings** on all text files via `.gitattributes`. This prevents CRLF shebangs from breaking husky hooks on Windows + WSL. If you have an existing clone on Windows, run `git add --renormalize .` after pulling the `.gitattributes` change to re-normalize your working tree.

## Continuous Integration

All pull requests must pass these checks:

| Check | Workflow | Description |
|-------|----------|-------------|
| Commit messages | `check-commits.yml` | Validates the branch name and every commit message |
| PR title | `pr-title.yml` | Validates the PR title (the squash commit message) |
| Linting | `ci.yml` (`lint`) | Runs `ruff check` and `ruff format --check` |
| Mock tests | `ci.yml` (`tests`) | Runs mock driver tests |
| Example validation | `ci.yml` (`tests`) | Validates example files syntax and imports |
| Frozen manifest | `ci.yml` (`tests`) | Verifies every `lib/*/` driver is declared in the upstream firmware manifest |

### Dependabot

`.github/dependabot.yml` opens one grouped pull request per ecosystem (GitHub Actions, pip, npm) each month, plus the security updates. Its commits and titles read `chore(deps): bump ...`, which never releases. `check-commits.yml` skips the branch name and commit checks for pull requests opened by `dependabot[bot]` and `pr-title.yml` accepts their `chore(deps):` title; every other pull request is checked as above. Major versions of the actions and `ruff` (same version across the organisation) are moved by hand. Dependabot pull requests are reviewed and merged by hand, never automatically.

## Releasing

Releases are handled automatically by [semantic-release](https://semantic-release.gitbook.io/) when commits are pushed to `main`. The version is determined from commit messages:

- `fix:` → patch bump (v1.0.0 → v1.0.1)
- `feat:` → minor bump (v1.0.0 → v1.1.0)
- `BREAKING CHANGE:` in commit body → major bump (v1.0.0 → v2.0.0)
- `docs:`, `style:`, `test:`, `ci:`, `chore:` → no release

semantic-release automatically updates the version in `pyproject.toml` and in every `lib/*/manifest.py` and `lib/*/package*.json` (`scripts/set_version.py`), generates `CHANGELOG.md`, creates a git tag, and publishes a GitHub release with the MicroPython firmware attached:

- **MicroPython firmware**: `steami-micropython-firmware-vX.Y.Z.hex` / `.bin`
- **Installable libraries**: the `.mpy` files of every `lib/*/package.json`, the list that `mpremote mip install github:steamicc/micropython-steami-lib/lib/<driver>` reads: every library of `lib/`. All but the modules of `lib/jacdac` and `lib/scd4x` are also frozen in the firmware of the STeaMi, so their packages are for another MicroPython board (see [Installing a driver](README.md#installing-a-driver-on-another-board)). `deps` names the libraries that another one needs; a test compares both lists with the sources. A release holds no folders, so `wsen_pads/device.mpy` is attached as `wsen_pads.device.mpy`. The files of Jacdac are also in `jacdac-mpy-vX.Y.Z.zip`. A port of Jacdac for another board has its own list, `lib/jacdac/package-<port>.json` (`docs/superpowers/specs/2026-12-26-jacdac-port-design.md`, "Adding a board"); the zip only holds the files of the STeaMi. Build them with `make library-mpy` (`VERSION=vX.Y.Z`), with the `mpy-cross` of the firmware; a file with viper code goes in `NATIVE` of `scripts/build_library_mpy.py`. Also in `SHA256SUMS`.
- **Public API**: `steami-api-vX.Y.Z.json`, the description the online editor ([python.steami.cc](https://python.steami.cc)) downloads for completion and parameter help. Also in `SHA256SUMS`.
- **Library sources**: `steami-lib-sources-vX.Y.Z.zip`, the Python sources of `lib/` for the simulator of the online editor. The root of the archive is the `/lib` folder of the board (`steami/__init__.py`, `gc9a01/device.py`, `jacdac.py`, ...): the packages of each driver and the top-level modules of `lib/jacdac`, `.py` files only (no examples, tests, `manifest.py` or README). Two drivers giving the same path fail the build. It is reproducible (sorted names, fixed date and permissions), so two builds of one commit have the same sha256. Build it with `make lib-sources` (`VERSION=vX.Y.Z`). Also in `SHA256SUMS`.

The API file lists, for each module a program imports, its classes (constructor parameters, methods, `proprietes` for properties and exposed attributes, `constantes` for class constants such as `Led.RED`; inherited members included, a method alias such as `interrupt_on_raising = interrupt_on_rising` counted as a method), functions, constants and `instances` (objects made at import time, such as `steami.Steami`), as `[name, default as source text or null]` parameters (`[name, default, true]` for a keyword-only parameter, after `*`: `Timer(-1, Timer.PERIODIC)` or `I2C(1, 100000)` raise on the board, `mode=` and `freq=` are needed; a required keyword-only parameter may follow an optional one). A default written `"..."` is an unknown default (optional, no meaningful value). The optional `types` keys, next to them, give the types of the parameters and results, from the annotations of `lib/` (see [Type annotations](#type-annotations)) and, for the MicroPython modules, from the table `TYPES` of `scripts/micropython_api.py`; the top-level `types` gives the values of each type name. The optional `sous_modules` describes in the same form the `const` module of each package (`from bme280.const import OSRS_X2`), but the one of `steami`, which is internal; its optional `choix` lists the constants that the types of the parameters name, the settings a program chooses. These keys were added without changing `format`: a reader ignores the keys it does not know. `python` lists the names of `builtins` (not `const` nor what `boot.py` imports, see the docstring), and `noms`, in `time`, `random`, `math` and `machine`, every public name of the module, described or not: the editor may report any other one. The exact format is described in the docstring of `scripts/extract_api.py`. Modules with `"source": "lib"` come from the sources of `lib/` (public names only: for `steami`, the `_SUBMODULES` table; for a package with an `__all__`, that list; without one, what its `__init__.py` imports from the library; a module left with no public name fails the run). Modules with `"source": "micropython"` (`time`, `random`, `math`, `gc`, `struct`, `sys` and `machine`, with its classes `Pin`, `ADC`, `I2C`, `SPI`, `UART`, `Timer`, `RTC`, `PWM`, `SoftI2C`, `SoftSPI`, `WDT` and `Signal`) come from the table written by hand in `scripts/micropython_api.py`, whose names and signatures were checked against the C sources of the firmware (`py/`, `extmod/`, `ports/stm32/` of the fork, with the options of the STEAM32_WB55RG board): no stubs are read, because they describe other boards and CPython. Build it with `make api` (`VERSION=vX.Y.Z`, written to `.build/api/steami-api-<VERSION>.json`); it needs only the standard library. The table records the MicroPython version it is for (`VERSION`); the pull request workflow `firmware.yml` fails when `py/mpconfig.h` of the fork it builds has another version. When the firmware moves to another MicroPython or changes an option, check the table again against the C sources, then change `VERSION`. A new public name of `lib/` needs no change, but a name that cannot be resolved fails `make api` and its test.

`python` and `noms` come from `scripts/firmware_names.json`, which is never edited: `scripts/firmware_names.py` reads the name tables of `firmware.elf`, and the sources of the Python modules frozen over a module in C (`time`). `firmware.yml` fails when the file is not the one of the firmware it has just built, for example after a change in the fork. Then run `make micropython-update micropython-firmware firmware-names`, read what changes, and commit the file. `tests/test_firmware_names_hardware.py` compares it with a board.

`make stubs` (`VERSION=vX.Y.Z`) builds the typing stubs of `lib/`, the wheel `micropython-steami-stubs` in `.build/stubs/dist`, for the completion of VS Code (Pylance) and pyright. `scripts/build_stubs.py` writes them from the sources, with `stubgen` of mypy, and its docstring says what it adds; `bluetooth` and `aioble` are copied from [`stubs/`](stubs/README.md). Each release publishes them on [PyPI](https://pypi.org/project/micropython-steami-stubs/) with its version, after the release itself (jobs `build-stubs` and `publish-stubs` of `release.yml`). There is no password: PyPI trusts this repository, the workflow `release.yml` and the environment `pypi`, so none of the three can be renamed without changing the publisher on PyPI. To try a local build, in the folder of a program: `pip install --target typings <path of the wheel>`.

The DAPLink interface firmware is not attached: it is released by [steamicc/DAPLink](https://github.com/steamicc/DAPLink/releases), whose version names the firmware itself. The release notes link the latest DAPLink release at the time of the release (`stm32f103xb_steami32_if_crc.bin`). Releases made before this change still carry a `steami-daplink-firmware-vX.Y.Z` file named after the library version; it is not the firmware to use. `make daplink-firmware` still builds it locally.

To force a specific version manually (override):

```bash
make bump              # patch: v1.0.0 → v1.0.1
make bump PART=minor   # minor: v1.0.1 → v1.1.0
make bump PART=major   # major: v1.1.0 → v2.0.0
```

## MicroPython firmware build and deploy

The STeaMi board has two distinct firmwares:

- **MicroPython firmware** — runs on the STM32WB55 main MCU and exposes the drivers from this repository
- **DAPLink firmware** — runs on the STM32F103 interface chip and provides the I2C bridge, mass-storage, and CMSIS-DAP debug interface

The drivers in this repository are "frozen" into the **MicroPython firmware**. The Makefile automates cloning, building, and flashing both firmwares.

### MicroPython firmware

```bash
make micropython-firmware         # Clone micropython-steami (if needed), link local drivers, build
make micropython-update           # Refresh the MicroPython clone and board-specific submodules
make micropython-deploy           # Flash MicroPython firmware via pyOCD (default)
make micropython-deploy-openocd   # Flash MicroPython firmware via OpenOCD (alternative)
make micropython-deploy-usb       # Flash MicroPython firmware via DAPLink USB mass-storage (alternative)
make micropython-clean            # Clean MicroPython firmware build artifacts
make run SCRIPT=lib/steami_config/examples/show_config.py      # Run with live output
make deploy-script SCRIPT=lib/.../compass_calibration.py       # Deploy as main.py for autonomous use
make run-main                     # Re-execute main.py on the board
```

The legacy short names (`make firmware`, `make deploy`, etc.) are deprecated and now print an error message asking which firmware (MicroPython or DAPLink) you intended to target.

The MicroPython firmware source is cloned into `.build/micropython-steami/` (gitignored). A symbolic link replaces the submodule `lib/micropython-steami-lib` with your local working directory, so the firmware always includes your latest changes — even uncommitted ones.

Use `make micropython-firmware` for normal rebuilds from the existing local clone. Use `make micropython-update` only when you want to refresh the `micropython-steami` checkout itself or resync the board-specific submodules before rebuilding. If the firmware branch was rewritten upstream (for example, rebased on a new MicroPython release), `make micropython-update` moves the local branch to the new one and prints the previous commit, which stays in `git reflog`.

All these tools are included in the dev container. For local development, see the [Prerequisites](#prerequisites) section.

### DAPLink firmware

DAPLink is the firmware running on the STM32F103 interface chip. It provides the USB mass-storage, CMSIS-DAP debug interface, and the I2C bridge used by `daplink_bridge` / `daplink_flash` / `steami_config`.

DAPLink consists of **two parts**:

- **Bootloader** (first stage, flashed at `0x08000000`) — installed once at the factory, rarely updated. It provides the MAINTENANCE mode used to update the interface firmware. Updating it requires an external SWD probe.
- **Interface firmware** (second stage, flashed at `0x0800C000`, `DAPLINK_ROM_IF_START` of the DAPLink sources; anything lower overwrites the bootloader) — contains the I2C bridge, mass-storage, debug interface. Updated routinely, either via the MAINTENANCE USB volume or via an external SWD probe for recovery.

```bash
make daplink-firmware                    # Build the interface firmware (stm32f103xb_steami32_if)
make daplink-bootloader                  # Build the bootloader (stm32f103xb_bl)
make daplink-update                      # Refresh the DAPLink clone
make daplink-clean                       # Clean DAPLink build artifacts

# Routine interface update (no external probe)
make daplink-deploy                      # Alias for daplink-deploy-usb
make daplink-deploy-usb                  # Flash interface firmware via MAINTENANCE volume

# External SWD probe required (recovery, CI, bricked boards)
make daplink-deploy-pyocd                # Flash interface firmware via SWD (pyocd)
make daplink-deploy-openocd              # Flash interface firmware via SWD (openocd)
make daplink-deploy-bootloader           # Flash bootloader via SWD (default: pyocd)
make daplink-deploy-bootloader-pyocd     # Flash bootloader via SWD (pyocd)
make daplink-deploy-bootloader-openocd   # Flash bootloader via SWD (openocd)
```

The DAPLink source is cloned from [steamicc/DAPLink](https://github.com/steamicc/DAPLink) into `.build/DAPLink/` (gitignored). A Python virtualenv is created automatically inside the clone for the progen build tool.

**MAINTENANCE mode (USB path):** power on the board with the RESET button held until a `MAINTENANCE` USB volume appears (instead of the usual `STeaMi` volume). `make daplink-deploy-usb` copies the interface firmware to that volume and the board reboots automatically.

**External SWD probe (bootstrap warning):** the `daplink-deploy-*-pyocd` / `-openocd` and all `daplink-deploy-bootloader*` targets flash the DAPLink chip directly via SWD. They require an **external** probe (ST-Link, J-Link, or another CMSIS-DAP board) connected to the target board's SWD header. **A board cannot reflash its own on-board DAPLink via its own SWD pins** — use another board or a standalone probe. These paths are useful for recovering a bricked interface firmware, installing the bootloader at the factory, or automating CI flashing without manual button presses.

The SWD commands assume an ST-Link probe by default. To use a different probe (another DAPLink board, J-Link, …), override the OpenOCD or pyOCD configuration via `DAPLINK_OPENOCD_INTERFACE`, `DAPLINK_OPENOCD_TRANSPORT`, or `DAPLINK_PYOCD_TARGET` (see `env.mk`).

## Notes

* Keep implementations simple and readable
* Follow existing drivers as reference
* Ensure documentation (`README.md`) and examples are included for each driver
