# Changelog

All notable changes to this project will be documented in this file.
See [Conventional Commits](https://conventionalcommits.org) for commit guidelines.

# [0.98.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.97.3...v0.98.0) (2027-01-02)

### Features

* Publish MicroPython v1.30.0 firmware. ([#1092](https://github.com/steamicc/micropython-steami-lib/issues/1092)) ([0072e2b](https://github.com/steamicc/micropython-steami-lib/commit/0072e2b71e41d60e06d4b5137a9b8d59d34e6912))

## [0.97.3](https://github.com/steamicc/micropython-steami-lib/compare/v0.97.2...v0.97.3) (2026-12-30)

### Bug Fixes

* **steami:** Never cut the value shown by radio_messages.py. ([#1070](https://github.com/steamicc/micropython-steami-lib/issues/1070)) ([aaa5bea](https://github.com/steamicc/micropython-steami-lib/commit/aaa5beae05b949f685514359e413540ee8622714))

## [0.97.2](https://github.com/steamicc/micropython-steami-lib/compare/v0.97.1...v0.97.2) (2026-12-30)

### Bug Fixes

* **steami:** Open the I2C buses at 100 kHz by default. ([#1068](https://github.com/steamicc/micropython-steami-lib/issues/1068)) ([f5ba8ee](https://github.com/steamicc/micropython-steami-lib/commit/f5ba8eebd3cceaa0f886c70790bb3bc7790cb5b2))

## [0.97.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.97.0...v0.97.1) (2026-12-30)

### Bug Fixes

* **steami_screen:** Centre the menu items. ([#1064](https://github.com/steamicc/micropython-steami-lib/issues/1064)) ([48ea06a](https://github.com/steamicc/micropython-steami-lib/commit/48ea06a5b995b2f416dab99a7fe61f6e8d21a1f5))

# [0.97.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.96.4...v0.97.0) (2026-12-30)

### Features

* **jacdac:** Name the charger when a Power chain is silent. ([#1062](https://github.com/steamicc/micropython-steami-lib/issues/1062)) ([568ebef](https://github.com/steamicc/micropython-steami-lib/commit/568ebef8219e1491ee61f42a03edd6f7ea943230))

## [0.96.4](https://github.com/steamicc/micropython-steami-lib/compare/v0.96.3...v0.96.4) (2026-12-30)

### Bug Fixes

* **steami_screen:** Draw larger values and six menu rows on the V1c. ([#1061](https://github.com/steamicc/micropython-steami-lib/issues/1061)) ([1bc2311](https://github.com/steamicc/micropython-steami-lib/commit/1bc231143f7149da8b413789cf66b22bababea4a))

## [0.96.3](https://github.com/steamicc/micropython-steami-lib/compare/v0.96.2...v0.96.3) (2026-12-30)

## [0.96.2](https://github.com/steamicc/micropython-steami-lib/compare/v0.96.1...v0.96.2) (2026-12-30)

### Bug Fixes

* **steami:** Make the radio icons readable on 128 px, show the last message. ([#888](https://github.com/steamicc/micropython-steami-lib/issues/888)) ([1145e2b](https://github.com/steamicc/micropython-steami-lib/commit/1145e2bfb132deec7e65d462259e756d34803e01)), closes [#733](https://github.com/steamicc/micropython-steami-lib/issues/733) [#736](https://github.com/steamicc/micropython-steami-lib/issues/736)

## [0.96.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.96.0...v0.96.1) (2026-12-29)

### Bug Fixes

* **tooling:** Describe bluetooth and aioble in the typing stubs. ([#1057](https://github.com/steamicc/micropython-steami-lib/issues/1057)) ([2103de0](https://github.com/steamicc/micropython-steami-lib/commit/2103de0d15383757b2c85bc5dde81913da2eeca4)), closes [#1056](https://github.com/steamicc/micropython-steami-lib/issues/1056)

# [0.96.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.95.1...v0.96.0) (2026-12-29)

### Features

* Publish the typing stubs on PyPI. ([#1052](https://github.com/steamicc/micropython-steami-lib/issues/1052)) ([c38dc54](https://github.com/steamicc/micropython-steami-lib/commit/c38dc546325e8560168fafab244412259478e6ac)), closes [#427](https://github.com/steamicc/micropython-steami-lib/issues/427)

## [0.95.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.95.0...v0.95.1) (2026-12-29)

### Bug Fixes

* **jacdac:** Give back a module that changes kind, and retry an old Device. ([#1053](https://github.com/steamicc/micropython-steami-lib/issues/1053)) ([855a13e](https://github.com/steamicc/micropython-steami-lib/commit/855a13eae6292b0006137e123d4d2924593df3cd)), closes [#879](https://github.com/steamicc/micropython-steami-lib/issues/879)

# [0.95.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.94.0...v0.95.0) (2026-12-29)

### Features

* Add a mip package for every driver. ([#1051](https://github.com/steamicc/micropython-steami-lib/issues/1051)) ([a4719a0](https://github.com/steamicc/micropython-steami-lib/commit/a4719a0accc6c55ecf29e7c45e807d89c046fcda)), closes [#338](https://github.com/steamicc/micropython-steami-lib/issues/338)

# [0.94.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.93.23...v0.94.0) (2026-12-29)

### Features

* **jacdac:** Support the Breakout Board of the Climate Action Kit. ([#1045](https://github.com/steamicc/micropython-steami-lib/issues/1045)) ([c945802](https://github.com/steamicc/micropython-steami-lib/commit/c945802e4de4af83d9b8e50b23a038672e4a3a08))

## [0.93.23](https://github.com/steamicc/micropython-steami-lib/compare/v0.93.22...v0.93.23) (2026-12-29)

### Bug Fixes

* **vl53l1x:** Let the previous measure end before new settings. ([#1039](https://github.com/steamicc/micropython-steami-lib/issues/1039)) ([6bfa58f](https://github.com/steamicc/micropython-steami-lib/commit/6bfa58fce6b23e5295ed2bcc09aff23736a7b440))

## [0.93.22](https://github.com/steamicc/micropython-steami-lib/compare/v0.93.21...v0.93.22) (2026-12-29)

### Bug Fixes

* **apds9960:** Keep the settings and wait for the first measure. ([#1034](https://github.com/steamicc/micropython-steami-lib/issues/1034)) ([1e22355](https://github.com/steamicc/micropython-steami-lib/commit/1e223557ebf8d1c36210ca402c5eece08c8fe39c))
* **bq27441:** Refuse another chip or a failed configuration. ([#1032](https://github.com/steamicc/micropython-steami-lib/issues/1032)) ([0bfb0c4](https://github.com/steamicc/micropython-steami-lib/commit/0bfb0c4c6cfe222767ccab63248808d1335b0204))
* **mcp23009e:** Read the level asked and refuse a pin above 7. ([#1031](https://github.com/steamicc/micropython-steami-lib/issues/1031)) ([d7891e4](https://github.com/steamicc/micropython-steami-lib/commit/d7891e491670a04f51884428657da7c782738c26))
* **wsen-pads:** Switch the low-pass filter off at start. ([#1033](https://github.com/steamicc/micropython-steami-lib/issues/1033)) ([83c898e](https://github.com/steamicc/micropython-steami-lib/commit/83c898e7a4b8fe850e29093cbe6ee3872ee9b2eb))

## [0.93.21](https://github.com/steamicc/micropython-steami-lib/compare/v0.93.20...v0.93.21) (2026-12-29)

## [0.93.20](https://github.com/steamicc/micropython-steami-lib/compare/v0.93.19...v0.93.20) (2026-12-29)

### Bug Fixes

* **bme280:** Align reset, disabled channels and times with Arduino. ([#1012](https://github.com/steamicc/micropython-steami-lib/issues/1012)) ([fdccffc](https://github.com/steamicc/micropython-steami-lib/commit/fdccffc06d17ebb84203e1836b042b6f0af73866))
* **lis2mdl:** Refuse another chip and accept a scale of 0. ([#1018](https://github.com/steamicc/micropython-steami-lib/issues/1018)) ([00c66c2](https://github.com/steamicc/micropython-steami-lib/commit/00c66c2fe8f1f106f045bbd5ddd69f5ca588286e))

## [0.93.19](https://github.com/steamicc/micropython-steami-lib/compare/v0.93.18...v0.93.19) (2026-12-29)

### Bug Fixes

* **ism330dl:** Name the motions with an underscore, as in Arduino. ([#1022](https://github.com/steamicc/micropython-steami-lib/issues/1022)) ([b970b7f](https://github.com/steamicc/micropython-steami-lib/commit/b970b7f3fe20b1ffd83356ce28f1ea5cc803f957))

## [0.93.18](https://github.com/steamicc/micropython-steami-lib/compare/v0.93.17...v0.93.18) (2026-12-29)

## [0.93.17](https://github.com/steamicc/micropython-steami-lib/compare/v0.93.16...v0.93.17) (2026-12-29)

## [0.93.16](https://github.com/steamicc/micropython-steami-lib/compare/v0.93.15...v0.93.16) (2026-12-29)

### Bug Fixes

* **daplink_bridge:** Wait longer for the DAPLink chip in the examples. ([#994](https://github.com/steamicc/micropython-steami-lib/issues/994)) ([29b905b](https://github.com/steamicc/micropython-steami-lib/commit/29b905b628bea422aa3861a4c03383b41692a027))

## [0.93.15](https://github.com/steamicc/micropython-steami-lib/compare/v0.93.14...v0.93.15) (2026-12-29)

### Bug Fixes

* **jacdac:** Give no zero from a sensor that has just restarted. ([#986](https://github.com/steamicc/micropython-steami-lib/issues/986)) ([d8d058f](https://github.com/steamicc/micropython-steami-lib/commit/d8d058f866b9ce352bb63c5e9bb21eb1d97270df))

## [0.93.14](https://github.com/steamicc/micropython-steami-lib/compare/v0.93.13...v0.93.14) (2026-12-29)

### Bug Fixes

* **jacdac:** See a second restart that comes right after one. ([#985](https://github.com/steamicc/micropython-steami-lib/issues/985)) ([ce6c3c3](https://github.com/steamicc/micropython-steami-lib/commit/ce6c3c36a8cc66e243b84b86af7b9cc7c35f51bf))

## [0.93.13](https://github.com/steamicc/micropython-steami-lib/compare/v0.93.12...v0.93.13) (2026-12-29)

### Bug Fixes

* **jacdac:** Count a press made before the announce of a restart. ([#984](https://github.com/steamicc/micropython-steami-lib/issues/984)) ([6ae55a6](https://github.com/steamicc/micropython-steami-lib/commit/6ae55a61cd622517f3a0bcfaa4f0e3c0dca9385b))

## [0.93.12](https://github.com/steamicc/micropython-steami-lib/compare/v0.93.11...v0.93.12) (2026-12-29)

### Bug Fixes

* **jacdac:** Start the background again after a Ctrl-C. ([#990](https://github.com/steamicc/micropython-steami-lib/issues/990)) ([9dca22c](https://github.com/steamicc/micropython-steami-lib/commit/9dca22cef4627bb2bc98d5375e5f7f19eaa400ae))

## [0.93.11](https://github.com/steamicc/micropython-steami-lib/compare/v0.93.10...v0.93.11) (2026-12-29)

### Bug Fixes

* **jacdac:** Use the first 64 LEDs of a longer ring. ([#989](https://github.com/steamicc/micropython-steami-lib/issues/989)) ([3007f1d](https://github.com/steamicc/micropython-steami-lib/commit/3007f1d30bdd679adc562608563a8681f30f7f78))

## [0.93.10](https://github.com/steamicc/micropython-steami-lib/compare/v0.93.9...v0.93.10) (2026-12-29)

### Bug Fixes

* **jacdac:** Read again a value kept for more than 6 days. ([#988](https://github.com/steamicc/micropython-steami-lib/issues/988)) ([65c96b9](https://github.com/steamicc/micropython-steami-lib/commit/65c96b9883280ea78ad1052d9d08d8dd9248e618))

## [0.93.9](https://github.com/steamicc/micropython-steami-lib/compare/v0.93.8...v0.93.9) (2026-12-29)

### Bug Fixes

* **jacdac:** Keep the read in progress when a handler calls get(). ([#987](https://github.com/steamicc/micropython-steami-lib/issues/987)) ([62dcf6e](https://github.com/steamicc/micropython-steami-lib/commit/62dcf6edd56bdc4e830d0912ddee7ae08d9a12e4))

## [0.93.8](https://github.com/steamicc/micropython-steami-lib/compare/v0.93.7...v0.93.8) (2026-12-29)

### Bug Fixes

* **daplink_bridge:** Report the failed writes and the refused names. ([#978](https://github.com/steamicc/micropython-steami-lib/issues/978)) ([b5b6b83](https://github.com/steamicc/micropython-steami-lib/commit/b5b6b83ff0d1d96e868a18bdc6d8e00b88ee490d))

## [0.93.7](https://github.com/steamicc/micropython-steami-lib/compare/v0.93.6...v0.93.7) (2026-12-29)

### Bug Fixes

* **bq27441:** Leave the configuration mode after an error. ([#982](https://github.com/steamicc/micropython-steami-lib/issues/982)) ([3e25fc3](https://github.com/steamicc/micropython-steami-lib/commit/3e25fc39a3a10ef23a565d2c8edfc81f462589b2))

## [0.93.6](https://github.com/steamicc/micropython-steami-lib/compare/v0.93.5...v0.93.6) (2026-12-29)

### Bug Fixes

* **lis2mdl:** Return the new measurement in one-shot mode. ([#980](https://github.com/steamicc/micropython-steami-lib/issues/980)) ([a55219a](https://github.com/steamicc/micropython-steami-lib/commit/a55219aa809c06aa4cddae0a2c4c424e618057f3))

## [0.93.5](https://github.com/steamicc/micropython-steami-lib/compare/v0.93.4...v0.93.5) (2026-12-29)

### Bug Fixes

* **bme280:** Start without the old settings and wait for the first value. ([#979](https://github.com/steamicc/micropython-steami-lib/issues/979)) ([f8f80cb](https://github.com/steamicc/micropython-steami-lib/commit/f8f80cb88d0ce148be249183f548b1e19df8500e))

## [0.93.4](https://github.com/steamicc/micropython-steami-lib/compare/v0.93.3...v0.93.4) (2026-12-29)

### Bug Fixes

* **jacdac:** Write a kept state again in the background after a restart. ([#951](https://github.com/steamicc/micropython-steami-lib/issues/951)) ([ac220f0](https://github.com/steamicc/micropython-steami-lib/commit/ac220f0046b7927f32e602450939d9815e7ddc29)), closes [#940](https://github.com/steamicc/micropython-steami-lib/issues/940)

## [0.93.3](https://github.com/steamicc/micropython-steami-lib/compare/v0.93.2...v0.93.3) (2026-12-29)

### Bug Fixes

* **jacdac:** Show the image and set the angle again after a restart. ([#942](https://github.com/steamicc/micropython-steami-lib/issues/942)) ([c8f4211](https://github.com/steamicc/micropython-steami-lib/commit/c8f42111e579f46ce574600311bd1395c6c65d67)), closes [#940](https://github.com/steamicc/micropython-steami-lib/issues/940) [#940](https://github.com/steamicc/micropython-steami-lib/issues/940)
* **mcp23009e:** Keep the level of the other outputs in set_level(). ([#981](https://github.com/steamicc/micropython-steami-lib/issues/981)) ([eadc55e](https://github.com/steamicc/micropython-steami-lib/commit/eadc55e1e7b730da85240942ae310e7b0eab0b55))

## [0.93.2](https://github.com/steamicc/micropython-steami-lib/compare/v0.93.1...v0.93.2) (2026-12-28)

### Bug Fixes

* **bq27441:** Wait for the gauge after a reset before its configuration. ([#962](https://github.com/steamicc/micropython-steami-lib/issues/962)) ([fcde4ee](https://github.com/steamicc/micropython-steami-lib/commit/fcde4eebde8a04b6b3dc61cf65e19d6a11284cec))

## [0.93.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.93.0...v0.93.1) (2026-12-28)

### Bug Fixes

* **bq27441:** Send one byte per write and wait between packets. ([#960](https://github.com/steamicc/micropython-steami-lib/issues/960)) ([53ec628](https://github.com/steamicc/micropython-steami-lib/commit/53ec628bc03fa0c76c77a50605ccbb9c962e5bcb))

# [0.93.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.92.0...v0.93.0) (2026-12-28)

### Features

* **jacdac:** Install only the drivers of the modules. ([#958](https://github.com/steamicc/micropython-steami-lib/issues/958)) ([55e9c9f](https://github.com/steamicc/micropython-steami-lib/commit/55e9c9fd7584e95e4d7824c39f9203266a634aa3))

# [0.92.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.91.6...v0.92.0) (2026-12-28)

### Features

* **jacdac:** Show the frames to a computer connected by USB. ([#957](https://github.com/steamicc/micropython-steami-lib/issues/957)) ([603c1bc](https://github.com/steamicc/micropython-steami-lib/commit/603c1bc4c7a1be473e33aed5a1daeeeb0f15ca4f))

## [0.91.6](https://github.com/steamicc/micropython-steami-lib/compare/v0.91.5...v0.91.6) (2026-12-28)

### Bug Fixes

* **jacdac:** Ask for silence on the line before a frame. ([#950](https://github.com/steamicc/micropython-steami-lib/issues/950)) ([9f1274a](https://github.com/steamicc/micropython-steami-lib/commit/9f1274a911d75cf18d32855fc8b70fc0d22be7f3))

## [0.91.5](https://github.com/steamicc/micropython-steami-lib/compare/v0.91.4...v0.91.5) (2026-12-27)

### Bug Fixes

* **steami:** Keep listening while another board sends a message. ([#955](https://github.com/steamicc/micropython-steami-lib/issues/955)) ([82ebf35](https://github.com/steamicc/micropython-steami-lib/commit/82ebf35d46533ed0683c265b77510e03bbab4ac6))

## [0.91.4](https://github.com/steamicc/micropython-steami-lib/compare/v0.91.3...v0.91.4) (2026-12-27)

### Bug Fixes

* **im34dt05:** Wait for the output to settle before the first level. ([#949](https://github.com/steamicc/micropython-steami-lib/issues/949)) ([f29d654](https://github.com/steamicc/micropython-steami-lib/commit/f29d654c154a17bb7fabcaf58fa89a571efe7361))

## [0.91.3](https://github.com/steamicc/micropython-steami-lib/compare/v0.91.2...v0.91.3) (2026-12-27)

### Bug Fixes

* **steami_config:** Refuse to save an infinite or NaN calibration. ([#947](https://github.com/steamicc/micropython-steami-lib/issues/947)) ([4735430](https://github.com/steamicc/micropython-steami-lib/commit/4735430fee1a1634d94027f69ab1ea9743e6ba88))

## [0.91.2](https://github.com/steamicc/micropython-steami-lib/compare/v0.91.1...v0.91.2) (2026-12-27)

### Bug Fixes

* **jacdac:** Keep only the frames of the board 1 ms apart. ([#941](https://github.com/steamicc/micropython-steami-lib/issues/941)) ([84495c0](https://github.com/steamicc/micropython-steami-lib/commit/84495c0bd00e9ccec3330ecb9b4ace8b7cd69130)), closes [#924](https://github.com/steamicc/micropython-steami-lib/issues/924)

## [0.91.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.91.0...v0.91.1) (2026-12-27)

### Bug Fixes

* **jacdac:** Check received frames as the reference does. ([#937](https://github.com/steamicc/micropython-steami-lib/issues/937)) ([6ac80ea](https://github.com/steamicc/micropython-steami-lib/commit/6ac80ea0520ca1114bb733c46b35d8b3daf9dda1)), closes [#936](https://github.com/steamicc/micropython-steami-lib/issues/936)

# [0.91.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.90.0...v0.91.0) (2026-12-27)

### Features

* **jacdac:** Let objects share, keep and give back their modules. ([#935](https://github.com/steamicc/micropython-steami-lib/issues/935)) ([adb9d00](https://github.com/steamicc/micropython-steami-lib/commit/adb9d00ffe3d5390321922c758d25bb9e3d55107)), closes [#929](https://github.com/steamicc/micropython-steami-lib/issues/929) [#918](https://github.com/steamicc/micropython-steami-lib/issues/918)

# [0.90.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.89.12...v0.90.0) (2026-12-27)

### Features

* **jacdac:** Add the driver of the pH Sensor. ([#933](https://github.com/steamicc/micropython-steami-lib/issues/933)) ([c3d8add](https://github.com/steamicc/micropython-steami-lib/commit/c3d8addb2f8a8a575496549a984fec27cd3c5179))

## [0.89.12](https://github.com/steamicc/micropython-steami-lib/compare/v0.89.11...v0.89.12) (2026-12-27)

## [0.89.11](https://github.com/steamicc/micropython-steami-lib/compare/v0.89.10...v0.89.11) (2026-12-27)

## [0.89.10](https://github.com/steamicc/micropython-steami-lib/compare/v0.89.9...v0.89.10) (2026-12-27)

### Bug Fixes

* **jacdac:** Keep 1 ms between the end of a frame and the next one. ([#920](https://github.com/steamicc/micropython-steami-lib/issues/920)) ([cac08de](https://github.com/steamicc/micropython-steami-lib/commit/cac08de24b7f710a47475146c68dc3360e05a5a7))

## [0.89.9](https://github.com/steamicc/micropython-steami-lib/compare/v0.89.8...v0.89.9) (2026-12-27)

### Bug Fixes

* **jacdac:** Send background frames with interrupts off but the REPL's. ([#919](https://github.com/steamicc/micropython-steami-lib/issues/919)) ([e94490d](https://github.com/steamicc/micropython-steami-lib/commit/e94490d4d17adef7d6a26238046e85930119b027))

## [0.89.8](https://github.com/steamicc/micropython-steami-lib/compare/v0.89.7...v0.89.8) (2026-12-26)

### Bug Fixes

* **apds9960:** Read a recent light after an unseen gesture. ([#912](https://github.com/steamicc/micropython-steami-lib/issues/912)) ([ddffbd5](https://github.com/steamicc/micropython-steami-lib/commit/ddffbd5ea318e13b383b8ff5dba1a8d8870d7f3b))

## [0.89.7](https://github.com/steamicc/micropython-steami-lib/compare/v0.89.6...v0.89.7) (2026-12-26)

### Bug Fixes

* **apds9960:** Count the time left to a gesture from its start. ([#910](https://github.com/steamicc/micropython-steami-lib/issues/910)) ([9444af0](https://github.com/steamicc/micropython-steami-lib/commit/9444af0330b3a1bd781541a8cc1e12fa3fc16630))

## [0.89.6](https://github.com/steamicc/micropython-steami-lib/compare/v0.89.5...v0.89.6) (2026-12-26)

### Bug Fixes

* **apds9960:** Measure the light while an object holds the gestures. ([#908](https://github.com/steamicc/micropython-steami-lib/issues/908)) ([0e37ae1](https://github.com/steamicc/micropython-steami-lib/commit/0e37ae1037fd1eaf9734b09ddddd06f5e509b010))

## [0.89.5](https://github.com/steamicc/micropython-steami-lib/compare/v0.89.4...v0.89.5) (2026-12-26)

## [0.89.4](https://github.com/steamicc/micropython-steami-lib/compare/v0.89.3...v0.89.4) (2026-12-26)

### Bug Fixes

* **jacdac:** Declare the attributes of the byte base. ([#905](https://github.com/steamicc/micropython-steami-lib/issues/905)) ([f094436](https://github.com/steamicc/micropython-steami-lib/commit/f094436ef8ac8864d5f48ba8c93eb4103a23e444)), closes [#904](https://github.com/steamicc/micropython-steami-lib/issues/904)

## [0.89.3](https://github.com/steamicc/micropython-steami-lib/compare/v0.89.2...v0.89.3) (2026-12-26)

## [0.89.2](https://github.com/steamicc/micropython-steami-lib/compare/v0.89.1...v0.89.2) (2026-12-26)

### Bug Fixes

* **jacdac:** Ask a sensor for a reading to make it ready. ([#897](https://github.com/steamicc/micropython-steami-lib/issues/897)) ([336a5e8](https://github.com/steamicc/micropython-steami-lib/commit/336a5e8db99e60955ef621ab81fac4956ea2add8))

## [0.89.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.89.0...v0.89.1) (2026-12-26)

### Bug Fixes

* **lis2mdl:** Let the measurement end before a soft reset. ([#894](https://github.com/steamicc/micropython-steami-lib/issues/894)) ([688c7b6](https://github.com/steamicc/micropython-steami-lib/commit/688c7b6fffedb4cc0a399f8d57c598a05c190ae2))

# [0.89.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.88.0...v0.89.0) (2026-12-25)

### Features

* **steami_screen:** Draw vector faces in the style of the idle eyes. ([#892](https://github.com/steamicc/micropython-steami-lib/issues/892)) ([4f3a049](https://github.com/steamicc/micropython-steami-lib/commit/4f3a0491a738aa72178d81530ce5f61952368fd9))

# [0.88.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.87.2...v0.88.0) (2026-12-25)

### Features

* **jacdac:** Add the Line Sensor and the other Climate Action Kit modules. ([#890](https://github.com/steamicc/micropython-steami-lib/issues/890)) ([42bd2d4](https://github.com/steamicc/micropython-steami-lib/commit/42bd2d4a6aeb38e0411ffcb8ed567b9a52b029bc))

## [0.87.2](https://github.com/steamicc/micropython-steami-lib/compare/v0.87.1...v0.87.2) (2026-12-25)

### Bug Fixes

* **jacdac:** Keep the emulator loop running while it sends a line. ([#887](https://github.com/steamicc/micropython-steami-lib/issues/887)) ([833645e](https://github.com/steamicc/micropython-steami-lib/commit/833645ea7463f9be61204a064238580c97acb416)), closes [#814](https://github.com/steamicc/micropython-steami-lib/issues/814)

## [0.87.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.87.0...v0.87.1) (2026-12-25)

### Bug Fixes

* **jacdac:** Handle a module restart once and tidy choose(). ([#885](https://github.com/steamicc/micropython-steami-lib/issues/885)) ([d9576f4](https://github.com/steamicc/micropython-steami-lib/commit/d9576f413ec1a7ce988df895c98d6698908f60da)), closes [#869](https://github.com/steamicc/micropython-steami-lib/issues/869) [#879](https://github.com/steamicc/micropython-steami-lib/issues/879) [#776](https://github.com/steamicc/micropython-steami-lib/issues/776)

# [0.87.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.86.2...v0.87.0) (2026-12-25)

### Features

* **jacdac:** Add three sensors of the Climate Action Kit. ([#882](https://github.com/steamicc/micropython-steami-lib/issues/882)) ([6c07f6c](https://github.com/steamicc/micropython-steami-lib/commit/6c07f6ca8a0c56fffe8cd35bb5b640ce89073ff7)), closes [#880](https://github.com/steamicc/micropython-steami-lib/issues/880)

## [0.86.2](https://github.com/steamicc/micropython-steami-lib/compare/v0.86.1...v0.86.2) (2026-12-25)

### Bug Fixes

* **jacdac:** Recover from module restarts and lost strip frames. ([#875](https://github.com/steamicc/micropython-steami-lib/issues/875)) ([bb1ddca](https://github.com/steamicc/micropython-steami-lib/commit/bb1ddca94f888f97d418b3ec141bd312d37175a3)), closes [#874](https://github.com/steamicc/micropython-steami-lib/issues/874)

## [0.86.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.86.0...v0.86.1) (2026-12-25)

### Bug Fixes

* **steami:** Wait longer for the DAPLink chip on the internal bus. ([#871](https://github.com/steamicc/micropython-steami-lib/issues/871)) ([b453971](https://github.com/steamicc/micropython-steami-lib/commit/b453971da53b229b83525308ccc63419bf2927ca))

# [0.86.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.85.0...v0.86.0) (2026-12-24)

### Features

* **vl53l1x:** Add a continuous mode with a mode, a budget and a period. ([#868](https://github.com/steamicc/micropython-steami-lib/issues/868)) ([12da821](https://github.com/steamicc/micropython-steami-lib/commit/12da8213da797a0442acd7d8a48a2f2e151d2118))

# [0.85.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.84.0...v0.85.0) (2026-12-24)

### Features

* **jacdac:** Add the Servo, RGB Strip and Power modules of the kit B. ([#860](https://github.com/steamicc/micropython-steami-lib/issues/860)) ([a7f3a3b](https://github.com/steamicc/micropython-steami-lib/commit/a7f3a3bb96de5f36e8f876e10e331aefa826ecce))

# [0.84.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.83.0...v0.84.0) (2026-12-24)

### Features

* **jacdac:** Add the Relay and Haptic modules of the kit B. ([#859](https://github.com/steamicc/micropython-steami-lib/issues/859)) ([e869dd7](https://github.com/steamicc/micropython-steami-lib/commit/e869dd7e2133e47d77427752a34c655d1539483b))

# [0.83.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.82.4...v0.83.0) (2026-12-24)

### Features

* **jacdac:** Add the three sensors of the KittenBot kit B. ([#858](https://github.com/steamicc/micropython-steami-lib/issues/858)) ([b10a94e](https://github.com/steamicc/micropython-steami-lib/commit/b10a94ea997341e93b6a92f1c46c6ee9b90e0f2d))

## [0.82.4](https://github.com/steamicc/micropython-steami-lib/compare/v0.82.3...v0.82.4) (2026-12-24)

### Bug Fixes

* **steami_screen:** Draw circles, triangles, compass and watch faster. ([#865](https://github.com/steamicc/micropython-steami-lib/issues/865)) ([20c132e](https://github.com/steamicc/micropython-steami-lib/commit/20c132ea7540939a781b4e50ec723a9a4be5ebc4))

## [0.82.3](https://github.com/steamicc/micropython-steami-lib/compare/v0.82.2...v0.82.3) (2026-12-24)

### Bug Fixes

* **steami_screen:** Draw the arcs of the V1c screen in viper. ([#863](https://github.com/steamicc/micropython-steami-lib/issues/863)) ([2ff8d20](https://github.com/steamicc/micropython-steami-lib/commit/2ff8d20392bf49d08ee1e4fe62cd9e80ee4ad3fa))

## [0.82.2](https://github.com/steamicc/micropython-steami-lib/compare/v0.82.1...v0.82.2) (2026-12-24)

### Bug Fixes

* **steami:** Draw the received radio icon from the calls of the program. ([#857](https://github.com/steamicc/micropython-steami-lib/issues/857)) ([280c920](https://github.com/steamicc/micropython-steami-lib/commit/280c920ef89f0853a7c69cb89426d1b3ba7b6601))

## [0.82.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.82.0...v0.82.1) (2026-12-24)

### Bug Fixes

* **steami_screen:** Draw nothing for a disc off the screen. ([#854](https://github.com/steamicc/micropython-steami-lib/issues/854)) ([77fd2c3](https://github.com/steamicc/micropython-steami-lib/commit/77fd2c367b018875023abda6399c42c96ee76f48))

# [0.82.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.81.6...v0.82.0) (2026-12-24)

### Features

* **steami_screen:** Send only some rows of the screen. ([#853](https://github.com/steamicc/micropython-steami-lib/issues/853)) ([337b909](https://github.com/steamicc/micropython-steami-lib/commit/337b90930604dda1e8238dcc2518f2f27ef0add6))

## [0.81.6](https://github.com/steamicc/micropython-steami-lib/compare/v0.81.5...v0.81.6) (2026-12-24)

### Bug Fixes

* **steami:** Tell when a radio message did not go out. ([#851](https://github.com/steamicc/micropython-steami-lib/issues/851)) ([5129db5](https://github.com/steamicc/micropython-steami-lib/commit/5129db53a972123d3f0f5bee57cdf5f3f65db31d))

## [0.81.5](https://github.com/steamicc/micropython-steami-lib/compare/v0.81.4...v0.81.5) (2026-12-23)

### Bug Fixes

* **jacdac:** Shorten the idle time before the final break. ([#850](https://github.com/steamicc/micropython-steami-lib/issues/850)) ([b9fec49](https://github.com/steamicc/micropython-steami-lib/commit/b9fec494942bed53bc6afc6005e477bb0b0e4a19))

## [0.81.4](https://github.com/steamicc/micropython-steami-lib/compare/v0.81.3...v0.81.4) (2026-12-23)

### Bug Fixes

* **jacdac:** Announce the board as a Jacdac client. ([#848](https://github.com/steamicc/micropython-steami-lib/issues/848)) ([5f73c6f](https://github.com/steamicc/micropython-steami-lib/commit/5f73c6f4f111dac6da52e16aae506d944ed28cb9))

## [0.81.3](https://github.com/steamicc/micropython-steami-lib/compare/v0.81.2...v0.81.3) (2026-12-23)

### Bug Fixes

* **jacdac:** Time the frame pauses on SysTick, not with sleep_us. ([#846](https://github.com/steamicc/micropython-steami-lib/issues/846)) ([7b8af35](https://github.com/steamicc/micropython-steami-lib/commit/7b8af35f9a57ca578219d28f8d89a2e51d1b043e))

## [0.81.2](https://github.com/steamicc/micropython-steami-lib/compare/v0.81.1...v0.81.2) (2026-12-23)

### Bug Fixes

* **vl53l1x:** Keep the clock and the serial port alive while waiting. ([#844](https://github.com/steamicc/micropython-steami-lib/issues/844)) ([de0694a](https://github.com/steamicc/micropython-steami-lib/commit/de0694ad8275b4f20e752549c9b7678f9c8d8782))

## [0.81.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.81.0...v0.81.1) (2026-12-23)

### Bug Fixes

* **steami:** Draw short radio turns at random. ([#840](https://github.com/steamicc/micropython-steami-lib/issues/840)) ([4ab8e56](https://github.com/steamicc/micropython-steami-lib/commit/4ab8e56354fb260a44d83688b92fbda688abd3ec))

# [0.81.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.80.0...v0.81.0) (2026-12-23)

### Features

* Publish every name of MicroPython on the board. ([#838](https://github.com/steamicc/micropython-steami-lib/issues/838)) ([5739ca4](https://github.com/steamicc/micropython-steami-lib/commit/5739ca40edb9c03cd34f2ee9b7bb5d7034b786d9)), closes [#837](https://github.com/steamicc/micropython-steami-lib/issues/837)

# [0.80.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.79.2...v0.80.0) (2026-12-21)

### Features

* **steami:** Ship the V1a/V1b drivers outside the firmware. ([#829](https://github.com/steamicc/micropython-steami-lib/issues/829)) ([e0534bf](https://github.com/steamicc/micropython-steami-lib/commit/e0534bfcb1e7050697a50fbd78196a1e34efa662)), closes [#815](https://github.com/steamicc/micropython-steami-lib/issues/815)

## [0.79.2](https://github.com/steamicc/micropython-steami-lib/compare/v0.79.1...v0.79.2) (2026-12-20)

### Bug Fixes

* **steami:** Bound Gesture.read() by its timeout like the Arduino library. ([#826](https://github.com/steamicc/micropython-steami-lib/issues/826)) ([92826e0](https://github.com/steamicc/micropython-steami-lib/commit/92826e001db5729f2bbb73139cb1973f0f85f91b)), closes [#825](https://github.com/steamicc/micropython-steami-lib/issues/825)

## [0.79.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.79.0...v0.79.1) (2026-12-20)

### Bug Fixes

* **steami:** Round a decimal tone() duration down instead of raising. ([#819](https://github.com/steamicc/micropython-steami-lib/issues/819)) ([2628e3e](https://github.com/steamicc/micropython-steami-lib/commit/2628e3e10493e64f2dd684173417af6676f00abd)), closes [#813](https://github.com/steamicc/micropython-steami-lib/issues/813)

# [0.79.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.78.0...v0.79.0) (2026-12-20)

### Features

* **steami:** Attach the V1a/V1b drivers to the releases. ([#817](https://github.com/steamicc/micropython-steami-lib/issues/817)) ([a15e341](https://github.com/steamicc/micropython-steami-lib/commit/a15e341fef7c71bd904b3f3866e5e384451c1ef3))

# [0.78.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.77.0...v0.78.0) (2026-12-20)

### Features

* **tooling:** Tell the settings of a const submodule in the API file. ([#812](https://github.com/steamicc/micropython-steami-lib/issues/812)) ([9957d37](https://github.com/steamicc/micropython-steami-lib/commit/9957d37ebfff572effb6959482615b27a57ba07a)), closes [#811](https://github.com/steamicc/micropython-steami-lib/issues/811)

# [0.77.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.76.0...v0.77.0) (2026-12-20)

### Features

* **tooling:** Describe the const submodules in the API file. ([#810](https://github.com/steamicc/micropython-steami-lib/issues/810)) ([b66100f](https://github.com/steamicc/micropython-steami-lib/commit/b66100fa286f0ec738a50b67a2bd43a6fe1094ad)), closes [#809](https://github.com/steamicc/micropython-steami-lib/issues/809)

# [0.76.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.75.10...v0.76.0) (2026-12-20)

### Features

* **tooling:** Attach the library sources zip to each release. ([#808](https://github.com/steamicc/micropython-steami-lib/issues/808)) ([aaf8654](https://github.com/steamicc/micropython-steami-lib/commit/aaf86540cc09f7cd05a9bcd4511d35bc211c5dab))

## [0.75.10](https://github.com/steamicc/micropython-steami-lib/compare/v0.75.9...v0.75.10) (2026-12-20)

### Bug Fixes

* **wsen-pads:** Wait for the conversion in read_one_shot(). ([#806](https://github.com/steamicc/micropython-steami-lib/issues/806)) ([3e8dc0d](https://github.com/steamicc/micropython-steami-lib/commit/3e8dc0d924b7df715d59264b34ada09b02c115da))

## [0.75.9](https://github.com/steamicc/micropython-steami-lib/compare/v0.75.8...v0.75.9) (2026-12-20)

### Bug Fixes

* **wsen-pads:** Keep the continuous mode in read(). ([#801](https://github.com/steamicc/micropython-steami-lib/issues/801)) ([23c75f9](https://github.com/steamicc/micropython-steami-lib/commit/23c75f99d422af27933d5e573175fad0a52944a5))

## [0.75.8](https://github.com/steamicc/micropython-steami-lib/compare/v0.75.7...v0.75.8) (2026-12-20)

### Bug Fixes

* **lis2mdl:** Reject an unknown mode or data rate. ([#804](https://github.com/steamicc/micropython-steami-lib/issues/804)) ([67db4b1](https://github.com/steamicc/micropython-steami-lib/commit/67db4b151343866d0e5171dafc3a58dc7f10973b))

## [0.75.7](https://github.com/steamicc/micropython-steami-lib/compare/v0.75.6...v0.75.7) (2026-12-20)

### Bug Fixes

* **mcp23009e:** Remove the handler of an active-low pin on irq(None). ([#802](https://github.com/steamicc/micropython-steami-lib/issues/802)) ([dc0adec](https://github.com/steamicc/micropython-steami-lib/commit/dc0adec85b5550095d966b0864143388193cfa46))

## [0.75.6](https://github.com/steamicc/micropython-steami-lib/compare/v0.75.5...v0.75.6) (2026-12-20)

### Bug Fixes

* **wsen-pads:** Use low_noise in read_one_shot(). ([#803](https://github.com/steamicc/micropython-steami-lib/issues/803)) ([51429e4](https://github.com/steamicc/micropython-steami-lib/commit/51429e461053c4e3a49be9c0ad893eb5815953f5))

## [0.75.5](https://github.com/steamicc/micropython-steami-lib/compare/v0.75.4...v0.75.5) (2026-12-20)

### Bug Fixes

* **apds9960:** Decode an up-right gesture as RIGHT. ([#800](https://github.com/steamicc/micropython-steami-lib/issues/800)) ([3606aad](https://github.com/steamicc/micropython-steami-lib/commit/3606aadbf9b2e923f6c3e9de48fd5b628f32ce97))

## [0.75.4](https://github.com/steamicc/micropython-steami-lib/compare/v0.75.3...v0.75.4) (2026-12-20)

## [0.75.3](https://github.com/steamicc/micropython-steami-lib/compare/v0.75.2...v0.75.3) (2026-12-19)

## [0.75.2](https://github.com/steamicc/micropython-steami-lib/compare/v0.75.1...v0.75.2) (2026-12-18)

### Bug Fixes

* **jacdac:** Send frames with interrupts off and reuse fresh replies. ([#785](https://github.com/steamicc/micropython-steami-lib/issues/785)) ([a84f5d8](https://github.com/steamicc/micropython-steami-lib/commit/a84f5d891b71f258e1fce5102b831245e2936d64))

## [0.75.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.75.0...v0.75.1) (2026-12-18)

### Bug Fixes

* **steami:** Point the radio error to the wiki wireless stack page. ([#783](https://github.com/steamicc/micropython-steami-lib/issues/783)) ([931bbf9](https://github.com/steamicc/micropython-steami-lib/commit/931bbf99b89466f846f678b20fcb3ec1e4b0510a)), closes [#782](https://github.com/steamicc/micropython-steami-lib/issues/782)

# [0.75.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.74.0...v0.75.0) (2026-12-17)

### Features

* **steami:** Say in the banner when the board config has no revision. ([#781](https://github.com/steamicc/micropython-steami-lib/issues/781)) ([bd572f9](https://github.com/steamicc/micropython-steami-lib/commit/bd572f9da9b2e5abc655637731108bdb178452a8)), closes [#780](https://github.com/steamicc/micropython-steami-lib/issues/780)

# [0.74.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.73.0...v0.74.0) (2026-12-16)

### Features

* **jacdac:** Complete kit A (Keycap, Rotary, Slider, Magnet, choose). ([#777](https://github.com/steamicc/micropython-steami-lib/issues/777)) ([d904757](https://github.com/steamicc/micropython-steami-lib/commit/d9047570cebec1adfbf6b120b58f43489ea87aca))

# [0.73.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.72.2...v0.73.0) (2026-12-16)

### Features

* **jacdac:** Add the Jacdac bus, Light Sensor and RGB Ring. ([#774](https://github.com/steamicc/micropython-steami-lib/issues/774)) ([3c27de0](https://github.com/steamicc/micropython-steami-lib/commit/3c27de04ede86090ee2829c87a4455f7ec621c35)), closes [#770](https://github.com/steamicc/micropython-steami-lib/issues/770)

## [0.72.2](https://github.com/steamicc/micropython-steami-lib/compare/v0.72.1...v0.72.2) (2026-12-12)

### Bug Fixes

* **steami_screen:** Clear the full screen before scrolling. ([#767](https://github.com/steamicc/micropython-steami-lib/issues/767)) ([5a2aa54](https://github.com/steamicc/micropython-steami-lib/commit/5a2aa5437034439b8bc74985b38445e65b60eb11)), closes [#761](https://github.com/steamicc/micropython-steami-lib/issues/761)

## [0.72.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.72.0...v0.72.1) (2026-12-12)

### Bug Fixes

* **steami:** Reset radio message assembly on stop. ([#768](https://github.com/steamicc/micropython-steami-lib/issues/768)) ([548d0d8](https://github.com/steamicc/micropython-steami-lib/commit/548d0d87c0c036e2ba84f0c6afbd194b460798f7)), closes [#729](https://github.com/steamicc/micropython-steami-lib/issues/729)

# [0.72.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.71.0...v0.72.0) (2026-12-12)

### Features

* **steami:** Add Radio.sniff() and Radio.receive_frame() raw mode. ([#766](https://github.com/steamicc/micropython-steami-lib/issues/766)) ([a43cf00](https://github.com/steamicc/micropython-steami-lib/commit/a43cf00a185304b7906134a922ee29f9c923483a)), closes [#763](https://github.com/steamicc/micropython-steami-lib/issues/763)

# [0.71.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.70.0...v0.71.0) (2026-12-12)

### Features

* **steami:** UsbFile.is_empty() tells whether the file holds something. ([#765](https://github.com/steamicc/micropython-steami-lib/issues/765)) ([161efef](https://github.com/steamicc/micropython-steami-lib/commit/161efef79d689fc3a10d09bc4f33f909e783016c))

# [0.70.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.69.1...v0.70.0) (2026-12-11)


### Features

* **steami_screen:** Scroll a text across the screen. ([#758](https://github.com/steamicc/micropython-steami-lib/issues/758)) ([18db55a](https://github.com/steamicc/micropython-steami-lib/commit/18db55a28bb72f1f700f1a145b5ca8e9981a09d9)), closes [#755](https://github.com/steamicc/micropython-steami-lib/issues/755) [#755](https://github.com/steamicc/micropython-steami-lib/issues/755)


### Reverts

* **tooling:** Remove the 4 KB padding of the firmware files. ([#754](https://github.com/steamicc/micropython-steami-lib/issues/754)) ([ced30b2](https://github.com/steamicc/micropython-steami-lib/commit/ced30b28c245a9333187428b185d99cd746c3db8)), closes [#747](https://github.com/steamicc/micropython-steami-lib/issues/747) [#746](https://github.com/steamicc/micropython-steami-lib/issues/746)

## [0.69.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.69.0...v0.69.1) (2026-12-11)


### Bug Fixes

* **tooling:** Pad the firmware .bin and .hex to a 4 KB flash sector. ([#747](https://github.com/steamicc/micropython-steami-lib/issues/747)) ([d6fae24](https://github.com/steamicc/micropython-steami-lib/commit/d6fae2468462d347e866d60e01cd1a3c5623cbd8))

# [0.69.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.68.1...v0.69.0) (2026-12-11)


### Features

* **steami_screen:** Draw faces in the yellow of the idle eyes by default. ([#744](https://github.com/steamicc/micropython-steami-lib/issues/744)) ([00d1c48](https://github.com/steamicc/micropython-steami-lib/commit/00d1c489fc6689e99876c286e19f3184ac46dcba))

## [0.68.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.68.0...v0.68.1) (2026-12-11)


### Bug Fixes

* **steami:** Radio messages listen by themselves, booleans as integers. ([#745](https://github.com/steamicc/micropython-steami-lib/issues/745)) ([e6cff8f](https://github.com/steamicc/micropython-steami-lib/commit/e6cff8fd1ce716c8b7bff0f0f6280a4802296116)), closes [#742](https://github.com/steamicc/micropython-steami-lib/issues/742) [#726](https://github.com/steamicc/micropython-steami-lib/issues/726) [#739](https://github.com/steamicc/micropython-steami-lib/issues/739)

# [0.68.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.67.0...v0.68.0) (2026-12-10)


### Features

* **steami:** Radio waits for a quiet air before sending a message. ([#740](https://github.com/steamicc/micropython-steami-lib/issues/740)) ([4376017](https://github.com/steamicc/micropython-steami-lib/commit/4376017de91e2e52df7b1f0cdc75cf48d5316b0e)), closes [#738](https://github.com/steamicc/micropython-steami-lib/issues/738)

# [0.67.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.66.0...v0.67.0) (2026-12-10)


### Features

* **steami:** Radio activity icons, a skull face and key_from_text. ([#734](https://github.com/steamicc/micropython-steami-lib/issues/734)) ([39daf0b](https://github.com/steamicc/micropython-steami-lib/commit/39daf0b2faab931ee9669c5e5168727288c08a93)), closes [#732](https://github.com/steamicc/micropython-steami-lib/issues/732)

# [0.66.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.65.0...v0.66.0) (2026-12-10)


### Features

* **steami:** Radio sends and receives the kit's messages, with groups. ([#724](https://github.com/steamicc/micropython-steami-lib/issues/724)) ([08d28d0](https://github.com/steamicc/micropython-steami-lib/commit/08d28d0f5df5deeb331b92e1fa89a6abd91b6164)), closes [#723](https://github.com/steamicc/micropython-steami-lib/issues/723)

# [0.65.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.64.2...v0.65.0) (2026-12-10)


### Features

* **steami:** Encode the kit's radio messages into numbered frames. ([#722](https://github.com/steamicc/micropython-steami-lib/issues/722)) ([090c134](https://github.com/steamicc/micropython-steami-lib/commit/090c134546fe395f86f8d2ba5327ff1befd064c4)), closes [#721](https://github.com/steamicc/micropython-steami-lib/issues/721)

## [0.64.2](https://github.com/steamicc/micropython-steami-lib/compare/v0.64.1...v0.64.2) (2026-12-09)


### Bug Fixes

* **steami_screen:** Draw the 128 px graph labels inside the box. ([#716](https://github.com/steamicc/micropython-steami-lib/issues/716)) ([e981a6f](https://github.com/steamicc/micropython-steami-lib/commit/e981a6ff9e1321b126180dc162ad5ffb0e1e98ca)), closes [#715](https://github.com/steamicc/micropython-steami-lib/issues/715)

## [0.64.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.64.0...v0.64.1) (2026-12-09)


### Bug Fixes

* **steami_screen:** Raise subtitle lines until they fit the 128 px circle. ([#714](https://github.com/steamicc/micropython-steami-lib/issues/714)) ([bb1478a](https://github.com/steamicc/micropython-steami-lib/commit/bb1478a4517b30fd70c54f1a61a153335ec34740))

# [0.64.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.63.11...v0.64.0) (2026-12-08)


### Features

* **steami:** Add the Radio class for BLE advertising between boards. ([#710](https://github.com/steamicc/micropython-steami-lib/issues/710)) ([1347650](https://github.com/steamicc/micropython-steami-lib/commit/13476500535508055df4fffbb1d87b1197b60acf))

## [0.63.11](https://github.com/steamicc/micropython-steami-lib/compare/v0.63.10...v0.63.11) (2026-12-07)


### Bug Fixes

* **vl53l1x:** Shrink the range status code to fit the firmware flash. ([#705](https://github.com/steamicc/micropython-steami-lib/issues/705)) ([758cd00](https://github.com/steamicc/micropython-steami-lib/commit/758cd0048598bba376d844c7f884c18cd6e6cd76))

## [0.63.10](https://github.com/steamicc/micropython-steami-lib/compare/v0.63.9...v0.63.10) (2026-12-07)


### Bug Fixes

* **vl53l1x:** Return 0 and expose range_status() on an invalid measure. ([#703](https://github.com/steamicc/micropython-steami-lib/issues/703)) ([cfe7c9e](https://github.com/steamicc/micropython-steami-lib/commit/cfe7c9e8ab8cec2ea947bcc1c0ea2ade51acdc07))

## [0.63.9](https://github.com/steamicc/micropython-steami-lib/compare/v0.63.8...v0.63.9) (2026-12-06)


### Bug Fixes

* **steami_screen:** Keep the title off the graph value in graph_demo. ([#702](https://github.com/steamicc/micropython-steami-lib/issues/702)) ([397651c](https://github.com/steamicc/micropython-steami-lib/commit/397651cc68603680de4477c16b0bfc3c45a52b5e))

## [0.63.8](https://github.com/steamicc/micropython-steami-lib/compare/v0.63.7...v0.63.8) (2026-12-06)


### Bug Fixes

* **ci:** Set MICROPY_GIT_TAG and MICROPY_GIT_HASH in firmware builds. ([#701](https://github.com/steamicc/micropython-steami-lib/issues/701)) ([4b1d653](https://github.com/steamicc/micropython-steami-lib/commit/4b1d653718b3708c18e09b887c18d10f72139146))

## [0.63.7](https://github.com/steamicc/micropython-steami-lib/compare/v0.63.6...v0.63.7) (2026-12-06)

## [0.63.6](https://github.com/steamicc/micropython-steami-lib/compare/v0.63.5...v0.63.6) (2026-12-06)


### Bug Fixes

* **ism330dl:** Wait for the gyroscope transient at every ODR. ([#698](https://github.com/steamicc/micropython-steami-lib/issues/698)) ([97376c0](https://github.com/steamicc/micropython-steami-lib/commit/97376c01dbe5b72b5a29491e6f34cbf8f4ab3cfe))

## [0.63.5](https://github.com/steamicc/micropython-steami-lib/compare/v0.63.4...v0.63.5) (2026-12-06)

## [0.63.4](https://github.com/steamicc/micropython-steami-lib/compare/v0.63.3...v0.63.4) (2026-12-06)


### Bug Fixes

* **ism330dl:** Wait for the gyroscope turn-on time before the first read. ([#689](https://github.com/steamicc/micropython-steami-lib/issues/689)) ([57a9035](https://github.com/steamicc/micropython-steami-lib/commit/57a9035a1bf3befe0887a287517f7b1d91baf69f))

## [0.63.3](https://github.com/steamicc/micropython-steami-lib/compare/v0.63.2...v0.63.3) (2026-12-06)


### Bug Fixes

* Correct small bugs and texts in sensor examples. ([#685](https://github.com/steamicc/micropython-steami-lib/issues/685)) ([eb3860e](https://github.com/steamicc/micropython-steami-lib/commit/eb3860e5e220d7317f3cb1cd9d489822246fb91f)), closes [#683](https://github.com/steamicc/micropython-steami-lib/issues/683)

## [0.63.2](https://github.com/steamicc/micropython-steami-lib/compare/v0.63.1...v0.63.2) (2026-12-06)


### Bug Fixes

* Prevent data loss in config, flash and weather examples. ([#684](https://github.com/steamicc/micropython-steami-lib/issues/684)) ([194920a](https://github.com/steamicc/micropython-steami-lib/commit/194920a66fa66a2b59fea9fbf70d2e1a07c2c756)), closes [#682](https://github.com/steamicc/micropython-steami-lib/issues/682) [#682](https://github.com/steamicc/micropython-steami-lib/issues/682)

## [0.63.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.63.0...v0.63.1) (2026-12-06)

# [0.63.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.62.4...v0.63.0) (2026-12-03)


### Features

* **steami:** Add idle eyes boot screen helper. ([#678](https://github.com/steamicc/micropython-steami-lib/issues/678)) ([f54f6a6](https://github.com/steamicc/micropython-steami-lib/commit/f54f6a604bbd42823ec9c589a735228a38c452fb))

## [0.62.4](https://github.com/steamicc/micropython-steami-lib/compare/v0.62.3...v0.62.4) (2026-12-03)


### Bug Fixes

* **lis2mdl:** Align the examples with their Arduino twins. ([#669](https://github.com/steamicc/micropython-steami-lib/issues/669)) ([b8f4435](https://github.com/steamicc/micropython-steami-lib/commit/b8f4435fbefeb36d69ef06750fa1ca6e5e64a9a7)), closes [#668](https://github.com/steamicc/micropython-steami-lib/issues/668)

## [0.62.3](https://github.com/steamicc/micropython-steami-lib/compare/v0.62.2...v0.62.3) (2026-12-03)


### Bug Fixes

* **lis2mdl:** Say when an axis was not turned enough during a calibration. ([#667](https://github.com/steamicc/micropython-steami-lib/issues/667)) ([e733a01](https://github.com/steamicc/micropython-steami-lib/commit/e733a016d08ce4c4244225de1aea5272622b66d6)), closes [steamicc/arduino-steami-lib#501](https://github.com/steamicc/arduino-steami-lib/issues/501) [#666](https://github.com/steamicc/micropython-steami-lib/issues/666)

## [0.62.2](https://github.com/steamicc/micropython-steami-lib/compare/v0.62.1...v0.62.2) (2026-12-03)


### Bug Fixes

* **steami:** Align calibrate(), UsbFile.clear() and Pad.write() with Arduino. ([#665](https://github.com/steamicc/micropython-steami-lib/issues/665)) ([8231050](https://github.com/steamicc/micropython-steami-lib/commit/823105091bb604b357c5c3a731116c8b02c1bce0)), closes [#664](https://github.com/steamicc/micropython-steami-lib/issues/664)

## [0.62.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.62.0...v0.62.1) (2026-12-03)


### Bug Fixes

* **steami:** Base Proximity on the VL53L1X time-of-flight sensor. ([#663](https://github.com/steamicc/micropython-steami-lib/issues/663)) ([012ce7a](https://github.com/steamicc/micropython-steami-lib/commit/012ce7a0fc3f5a037f4cfb9a9d935a65aa1cb18b))

# [0.62.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.61.0...v0.62.0) (2026-12-03)


### Features

* **steami:** Add the LED, the pads, the USB file and more board functions. ([#661](https://github.com/steamicc/micropython-steami-lib/issues/661)) ([b211b3a](https://github.com/steamicc/micropython-steami-lib/commit/b211b3aef6ead3452bd10d19af265dc9b8a436d7))

# [0.61.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.60.1...v0.61.0) (2026-12-03)


### Features

* **steami:** Add Proximity and the battery capacity in mAh. ([#659](https://github.com/steamicc/micropython-steami-lib/issues/659)) ([e8c7a45](https://github.com/steamicc/micropython-steami-lib/commit/e8c7a45a57ef7b948d59c8815c172276cd233961))

## [0.60.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.60.0...v0.60.1) (2026-12-02)

# [0.60.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.59.1...v0.60.0) (2026-12-02)


### Features

* **steami_config:** Ask for a press on A before populate_demo_config writes. ([#651](https://github.com/steamicc/micropython-steami-lib/issues/651)) ([a6aa549](https://github.com/steamicc/micropython-steami-lib/commit/a6aa5498a2d973d5a4e88006bcfb53b7a0d2c9d8))

## [0.59.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.59.0...v0.59.1) (2026-12-02)


### Bug Fixes

* **mcp23009e:** Scan the board I2C buses and fix the address in i2c_scan. ([#647](https://github.com/steamicc/micropython-steami-lib/issues/647)) ([df47f82](https://github.com/steamicc/micropython-steami-lib/commit/df47f82d234011c0e859f5b9dd8a3294a0273f6f))

# [0.59.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.58.0...v0.59.0) (2026-12-02)


### Features

* **mcp23009e:** Add a music player example ported from the Arduino one. ([#645](https://github.com/steamicc/micropython-steami-lib/issues/645)) ([033f9d0](https://github.com/steamicc/micropython-steami-lib/commit/033f9d070a0577b56c3f641e11d989bb3f6d88c2))

# [0.58.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.57.9...v0.58.0) (2026-12-02)


### Features

* **im34dt05:** Port the five other Arduino examples to MicroPython. ([#643](https://github.com/steamicc/micropython-steami-lib/issues/643)) ([7c4920a](https://github.com/steamicc/micropython-steami-lib/commit/7c4920af670f0e546bb74365ed97151b40a6df37))

## [0.57.9](https://github.com/steamicc/micropython-steami-lib/compare/v0.57.8...v0.57.9) (2026-12-02)


### Bug Fixes

* **bq27441:** Read extended data with an integer block offset. ([#641](https://github.com/steamicc/micropython-steami-lib/issues/641)) ([d39afef](https://github.com/steamicc/micropython-steami-lib/commit/d39afef80fa8992e7c4741b0f795b6e3e45d2515))

## [0.57.8](https://github.com/steamicc/micropython-steami-lib/compare/v0.57.7...v0.57.8) (2026-12-02)


### Bug Fixes

* **steami_screen:** Round the gauge fill sweep as on Arduino. ([#635](https://github.com/steamicc/micropython-steami-lib/issues/635)) ([a8f5957](https://github.com/steamicc/micropython-steami-lib/commit/a8f5957f9b16cb1f03153853d1d43e761263a408))
* **steami:** Leave the accelerometer untouched when the compass is missing. ([#633](https://github.com/steamicc/micropython-steami-lib/issues/633)) ([9702d35](https://github.com/steamicc/micropython-steami-lib/commit/9702d354aa140c383113afe34b9f2f16d3c97a91))

## [0.57.7](https://github.com/steamicc/micropython-steami-lib/compare/v0.57.6...v0.57.7) (2026-12-02)


### Bug Fixes

* **bq27441:** Wait for CFGUPMODE to clear when leaving config mode. ([#631](https://github.com/steamicc/micropython-steami-lib/issues/631)) ([6f4a421](https://github.com/steamicc/micropython-steami-lib/commit/6f4a4213306c9573bf1a646c365a1885deb51b90))

## [0.57.6](https://github.com/steamicc/micropython-steami-lib/compare/v0.57.5...v0.57.6) (2026-12-02)


### Bug Fixes

* **steami:** Read the D-pad latch first and retry only failed directions. ([#639](https://github.com/steamicc/micropython-steami-lib/issues/639)) ([ec221e6](https://github.com/steamicc/micropython-steami-lib/commit/ec221e6deb9fa0539e7c395cb3591cdb9ec1e6c2)), closes [#423](https://github.com/steamicc/micropython-steami-lib/issues/423) [#637](https://github.com/steamicc/micropython-steami-lib/issues/637)

## [0.57.5](https://github.com/steamicc/micropython-steami-lib/compare/v0.57.4...v0.57.5) (2026-12-02)


### Bug Fixes

* **steami:** Read the config zone before the microphone stream starts. ([#638](https://github.com/steamicc/micropython-steami-lib/issues/638)) ([d4f2d56](https://github.com/steamicc/micropython-steami-lib/commit/d4f2d56b00ce369d243dc848c9641c078f9963cd)), closes [#636](https://github.com/steamicc/micropython-steami-lib/issues/636)

## [0.57.4](https://github.com/steamicc/micropython-steami-lib/compare/v0.57.3...v0.57.4) (2026-12-02)


### Bug Fixes

* **steami:** Read the D-pad level again after a bus error on its read. ([#606](https://github.com/steamicc/micropython-steami-lib/issues/606)) ([4250b6b](https://github.com/steamicc/micropython-steami-lib/commit/4250b6b79bc41be1ef2ce542ae556ed96005f957)), closes [#605](https://github.com/steamicc/micropython-steami-lib/issues/605) [#599](https://github.com/steamicc/micropython-steami-lib/issues/599)

## [0.57.3](https://github.com/steamicc/micropython-steami-lib/compare/v0.57.2...v0.57.3) (2026-12-02)


### Bug Fixes

* **im34dt05:** Fix the microphone review findings and align both libraries. ([#629](https://github.com/steamicc/micropython-steami-lib/issues/629)) ([623ef6a](https://github.com/steamicc/micropython-steami-lib/commit/623ef6a5a3ce6b469598ba3b3475086c7a607f80)), closes [#628](https://github.com/steamicc/micropython-steami-lib/issues/628)
* **ism330dl:** Keep the maze game score title off the walls. ([#626](https://github.com/steamicc/micropython-steami-lib/issues/626)) ([bc4a653](https://github.com/steamicc/micropython-steami-lib/commit/bc4a6530a35f801ac10e31e3c1980991b764150d)), closes [#625](https://github.com/steamicc/micropython-steami-lib/issues/625)

## [0.57.2](https://github.com/steamicc/micropython-steami-lib/compare/v0.57.1...v0.57.2) (2026-12-02)


### Bug Fixes

* **mcp23009e:** Do not keep a pin enabled, or INT asserted, after a bus error. ([#599](https://github.com/steamicc/micropython-steami-lib/issues/599)) ([8a9d3b7](https://github.com/steamicc/micropython-steami-lib/commit/8a9d3b73b45e913905e621f7c9df3f93f0a2f8c3)), closes [arduino-steami-lib#332](https://github.com/arduino-steami-lib/issues/332) [#330](https://github.com/steamicc/micropython-steami-lib/issues/330)

## [0.57.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.57.0...v0.57.1) (2026-12-02)


### Bug Fixes

* **steami_config:** Print the real cause of calibrate_temperature stops. ([#597](https://github.com/steamicc/micropython-steami-lib/issues/597)) ([245b985](https://github.com/steamicc/micropython-steami-lib/commit/245b985bd2c07f245249fdb98d48b4012217c886)), closes [#550](https://github.com/steamicc/micropython-steami-lib/issues/550)

# [0.57.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.56.0...v0.57.0) (2026-12-02)


### Features

* **bme280:** Add `dew_point_from()` to match Arduino `dewPointFrom()`. ([#598](https://github.com/steamicc/micropython-steami-lib/issues/598)) ([8531842](https://github.com/steamicc/micropython-steami-lib/commit/85318429b4fa34763bd04f3802b01fbfacb13d71))

# [0.56.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.55.0...v0.56.0) (2026-12-02)


### Features

* **daplink_flash:** Add the data_logger example of the Arduino library. ([#622](https://github.com/steamicc/micropython-steami-lib/issues/622)) ([f56c5a6](https://github.com/steamicc/micropython-steami-lib/commit/f56c5a60d8632cabd9c598609b1e0ae8117a3cf3))

# [0.55.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.54.0...v0.55.0) (2026-12-02)


### Features

* **steami_screen:** Add arc(), triangle(), text_width() and three examples. ([#620](https://github.com/steamicc/micropython-steami-lib/issues/620)) ([2bf3f13](https://github.com/steamicc/micropython-steami-lib/commit/2bf3f134708ace5f2fcd76cba8e9cbd9ad493804))

# [0.54.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.53.0...v0.54.0) (2026-12-02)


### Features

* **ssd1327:** Load custom greyscale tables with lookup() and linear_lookup(). ([#618](https://github.com/steamicc/micropython-steami-lib/issues/618)) ([27c978a](https://github.com/steamicc/micropython-steami-lib/commit/27c978a8a4addcff3b3bc80044725a8af916960e))

# [0.53.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.52.0...v0.53.0) (2026-12-02)


### Features

* **gc9a01:** Add invert(), rotate(), scroll() and port the Arduino examples. ([#616](https://github.com/steamicc/micropython-steami-lib/issues/616)) ([6d8cc7f](https://github.com/steamicc/micropython-steami-lib/commit/6d8cc7fc8bf1ea96995066135c9e8947b59c507c))

# [0.52.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.51.0...v0.52.0) (2026-12-02)


### Features

* **daplink_bridge:** Add the bridge_info example and read_error(). ([#614](https://github.com/steamicc/micropython-steami-lib/issues/614)) ([64c9ebd](https://github.com/steamicc/micropython-steami-lib/commit/64c9ebd879dd8c3415afd9fea8fcfdbf35954390))

# [0.51.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.50.0...v0.51.0) (2026-12-02)


### Features

* **bq27441:** Add the battery logger, charging and low battery examples. ([#612](https://github.com/steamicc/micropython-steami-lib/issues/612)) ([3744321](https://github.com/steamicc/micropython-steami-lib/commit/3744321d816b8d758f8c4c4ae6aaddfa20c79d90))

# [0.50.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.49.0...v0.50.0) (2026-12-02)


### Features

* **wsen-hids:** Add humidity alert example. ([#610](https://github.com/steamicc/micropython-steami-lib/issues/610)) ([8b27d7d](https://github.com/steamicc/micropython-steami-lib/commit/8b27d7d9d0a6078859f7a6fa86ffb375ddf15f12))

# [0.49.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.48.0...v0.49.0) (2026-12-02)


### Features

* **vl53l1x:** Add parking sensor, object counter and wave examples. ([#608](https://github.com/steamicc/micropython-steami-lib/issues/608)) ([2439c73](https://github.com/steamicc/micropython-steami-lib/commit/2439c7354b4a62642c6b4d84b61fb1b9fbd7c66a))

# [0.48.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.47.1...v0.48.0) (2026-12-02)


### Features

* **ble:** Add the BLE examples of the Arduino library. ([#604](https://github.com/steamicc/micropython-steami-lib/issues/604)) ([ac8c5e1](https://github.com/steamicc/micropython-steami-lib/commit/ac8c5e199c5be307c5655961195cda081704d7aa))

## [0.47.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.47.0...v0.47.1) (2026-12-02)


### Bug Fixes

* **ism330dl:** Wait for a sample at the default range in the constructor. ([#602](https://github.com/steamicc/micropython-steami-lib/issues/602)) ([051cf05](https://github.com/steamicc/micropython-steami-lib/commit/051cf05661f9cad52395982e893f3480ee3635ad)), closes [#601](https://github.com/steamicc/micropython-steami-lib/issues/601)

# [0.47.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.46.3...v0.47.0) (2026-11-30)


### Features

* **bme280:** Add altitude, comfort zone and dew point examples. ([#571](https://github.com/steamicc/micropython-steami-lib/issues/571)) ([5d1f4ac](https://github.com/steamicc/micropython-steami-lib/commit/5d1f4acc075d57c40cd91a7ac5ed50d22039608c)), closes [#568](https://github.com/steamicc/micropython-steami-lib/issues/568)

## [0.46.3](https://github.com/steamicc/micropython-steami-lib/compare/v0.46.2...v0.46.3) (2026-11-30)


### Bug Fixes

* **im34dt05:** Put the FFT arrays on the C stack. ([#566](https://github.com/steamicc/micropython-steami-lib/issues/566)) ([91eba12](https://github.com/steamicc/micropython-steami-lib/commit/91eba12d48bb615f584698c049971453a2b5910d)), closes [#565](https://github.com/steamicc/micropython-steami-lib/issues/565)

## [0.46.2](https://github.com/steamicc/micropython-steami-lib/compare/v0.46.1...v0.46.2) (2026-11-29)


### Bug Fixes

* **im34dt05:** Retry the frequency after a collect on MemoryError. ([#564](https://github.com/steamicc/micropython-steami-lib/issues/564)) ([9d48cdb](https://github.com/steamicc/micropython-steami-lib/commit/9d48cdb54018609eb93a19362ca0ea5776413b1f)), closes [#560](https://github.com/steamicc/micropython-steami-lib/issues/560) [#563](https://github.com/steamicc/micropython-steami-lib/issues/563)

## [0.46.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.46.0...v0.46.1) (2026-11-29)


### Bug Fixes

* **im34dt05:** Collect the heap and start again when the buffers do not fit. ([#560](https://github.com/steamicc/micropython-steami-lib/issues/560)) ([93c87b4](https://github.com/steamicc/micropython-steami-lib/commit/93c87b48c0c7e2f2e57d7dfd76450a375933b905)), closes [#559](https://github.com/steamicc/micropython-steami-lib/issues/559)

# [0.46.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.45.0...v0.46.0) (2026-11-29)


### Features

* **daplink_bridge:** Add firmware_version() reading the DAPLink release. ([#553](https://github.com/steamicc/micropython-steami-lib/issues/553)) ([0ee738c](https://github.com/steamicc/micropython-steami-lib/commit/0ee738ce97ca72292ecfec2c95589fc3a950752d))

# [0.45.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.44.0...v0.45.0) (2026-11-29)


### Features

* **bq27441:** Play the tamagotchi evolution sound on stage changes. ([#544](https://github.com/steamicc/micropython-steami-lib/issues/544)) ([c27f91b](https://github.com/steamicc/micropython-steami-lib/commit/c27f91b896f37bf8beac3bf3ed5ae3b8c0ceab19)), closes [#543](https://github.com/steamicc/micropython-steami-lib/issues/543)

# [0.44.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.43.0...v0.44.0) (2026-11-29)


### Features

* **steami_config:** Store the microphone dB SPL offset under mi. ([#542](https://github.com/steamicc/micropython-steami-lib/issues/542)) ([4fc7791](https://github.com/steamicc/micropython-steami-lib/commit/4fc77910d5a63116baa714ebcdb9551b998df606)), closes [#539](https://github.com/steamicc/micropython-steami-lib/issues/539)

# [0.43.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.42.0...v0.43.0) (2026-11-29)


### Features

* **steami:** Add the Microphone function class. ([#540](https://github.com/steamicc/micropython-steami-lib/issues/540)) ([86ba45f](https://github.com/steamicc/micropython-steami-lib/commit/86ba45fc106d53c307a789f9402f7a5eb62990d9)), closes [#539](https://github.com/steamicc/micropython-steami-lib/issues/539)

# [0.42.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.41.0...v0.42.0) (2026-11-29)


### Features

* **steami_config:** Refuse bad calibrations and say why save() failed. ([#534](https://github.com/steamicc/micropython-steami-lib/issues/534)) ([b5b6391](https://github.com/steamicc/micropython-steami-lib/commit/b5b6391e73cab26a660264fc07c67e14c9aa966d)), closes [#533](https://github.com/steamicc/micropython-steami-lib/issues/533)

# [0.41.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.40.0...v0.41.0) (2026-11-28)


### Features

* **im34dt05:** Add the _im34dt05 C module with SAI1 DMA capture. ([#532](https://github.com/steamicc/micropython-steami-lib/issues/532)) ([382175f](https://github.com/steamicc/micropython-steami-lib/commit/382175ff2f7d44c1ca0036905f900820c10249eb)), closes [#531](https://github.com/steamicc/micropython-steami-lib/issues/531) [#530](https://github.com/steamicc/micropython-steami-lib/issues/530)

# [0.40.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.39.0...v0.40.0) (2026-11-28)


### Features

* **im34dt05:** Add the IMP34DT05 Python driver over _im34dt05. ([#529](https://github.com/steamicc/micropython-steami-lib/issues/529)) ([6dd8c1f](https://github.com/steamicc/micropython-steami-lib/commit/6dd8c1fe707317b9f259747128442c17bd0a8fb8)), closes [#528](https://github.com/steamicc/micropython-steami-lib/issues/528) [#184](https://github.com/steamicc/micropython-steami-lib/issues/184)

# [0.39.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.38.9...v0.39.0) (2026-11-28)


### Features

* **im34dt05:** Add the portable PDM filter, level and FFT in C. ([#527](https://github.com/steamicc/micropython-steami-lib/issues/527)) ([017455d](https://github.com/steamicc/micropython-steami-lib/commit/017455dad945c1339914b87899739fcb6b3e39b5))

## [0.38.9](https://github.com/steamicc/micropython-steami-lib/compare/v0.38.8...v0.38.9) (2026-11-28)


### Bug Fixes

* **lis2mdl:** Align the tilt-compensated heading with the STeaMi axes. ([#500](https://github.com/steamicc/micropython-steami-lib/issues/500)) ([9b01181](https://github.com/steamicc/micropython-steami-lib/commit/9b01181ade2aea13e576131ac953469a664f3f6a)), closes [#344](https://github.com/steamicc/micropython-steami-lib/issues/344) [MPY#344](https://github.com/MPY/issues/344)

## [0.38.8](https://github.com/steamicc/micropython-steami-lib/compare/v0.38.7...v0.38.8) (2026-11-28)


### Bug Fixes

* **steami:** Keep the Buttons D-pad working beside the program callbacks. ([#522](https://github.com/steamicc/micropython-steami-lib/issues/522)) ([995943d](https://github.com/steamicc/micropython-steami-lib/commit/995943d54c9d2a1e416c24f4a072583fa402d419)), closes [#511](https://github.com/steamicc/micropython-steami-lib/issues/511) [#502](https://github.com/steamicc/micropython-steami-lib/issues/502) [#512](https://github.com/steamicc/micropython-steami-lib/issues/512)

## [0.38.7](https://github.com/steamicc/micropython-steami-lib/compare/v0.38.6...v0.38.7) (2026-11-28)


### Bug Fixes

* **steami:** Report every button tap made between two slow calls. ([#521](https://github.com/steamicc/micropython-steami-lib/issues/521)) ([342cd4c](https://github.com/steamicc/micropython-steami-lib/commit/342cd4c1ba577fc6a47bb9f23d6de8ba8b47b429)), closes [steamicc/arduino-steami-lib#346](https://github.com/steamicc/arduino-steami-lib/issues/346) [#341](https://github.com/steamicc/micropython-steami-lib/issues/341) [arduino-steami-lib#346](https://github.com/arduino-steami-lib/issues/346)

## [0.38.6](https://github.com/steamicc/micropython-steami-lib/compare/v0.38.5...v0.38.6) (2026-11-28)


### Bug Fixes

* **tooling:** Flash the DAPLink interface at 0x0800C000, above the bootloader. ([#519](https://github.com/steamicc/micropython-steami-lib/issues/519)) ([a37ee74](https://github.com/steamicc/micropython-steami-lib/commit/a37ee74ca196c4d6e4eea3eeca33c208f0f73d42)), closes [#516](https://github.com/steamicc/micropython-steami-lib/issues/516)

## [0.38.5](https://github.com/steamicc/micropython-steami-lib/compare/v0.38.4...v0.38.5) (2026-11-28)


### Bug Fixes

* **bq27441:** End the user config session in exit_config. ([#510](https://github.com/steamicc/micropython-steami-lib/issues/510)) ([a4d9db8](https://github.com/steamicc/micropython-steami-lib/commit/a4d9db8eaabc2baa4114bdc6a4343e4357406bc0)), closes [#509](https://github.com/steamicc/micropython-steami-lib/issues/509)

## [0.38.4](https://github.com/steamicc/micropython-steami-lib/compare/v0.38.3...v0.38.4) (2026-11-28)


### Bug Fixes

* **wsen-hids:** Drive the heater with CTRL_2 bit 1, not reserved bit 3. ([#508](https://github.com/steamicc/micropython-steami-lib/issues/508)) ([5feae21](https://github.com/steamicc/micropython-steami-lib/commit/5feae216476c86af204ee218da62cc4334413017)), closes [#507](https://github.com/steamicc/micropython-steami-lib/issues/507) [#507](https://github.com/steamicc/micropython-steami-lib/issues/507)

## [0.38.3](https://github.com/steamicc/micropython-steami-lib/compare/v0.38.2...v0.38.3) (2026-11-28)


### Bug Fixes

* **steami:** Keep a late tone() stop from silencing a newer tone. ([#506](https://github.com/steamicc/micropython-steami-lib/issues/506)) ([65ff165](https://github.com/steamicc/micropython-steami-lib/commit/65ff16556dcaae24db54ee42740d4125380f04bd)), closes [#505](https://github.com/steamicc/micropython-steami-lib/issues/505) [#496](https://github.com/steamicc/micropython-steami-lib/issues/496) [#505](https://github.com/steamicc/micropython-steami-lib/issues/505)

## [0.38.2](https://github.com/steamicc/micropython-steami-lib/compare/v0.38.1...v0.38.2) (2026-11-28)


### Bug Fixes

* **lis2mdl:** Reject samples=0 in the min/max calibrations. ([#504](https://github.com/steamicc/micropython-steami-lib/issues/504)) ([1c89457](https://github.com/steamicc/micropython-steami-lib/commit/1c894572c9892b2687cbce6cbb48468bbb035c44)), closes [steamicc/arduino-steami-lib#329](https://github.com/steamicc/arduino-steami-lib/issues/329) [#503](https://github.com/steamicc/micropython-steami-lib/issues/503)

## [0.38.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.38.0...v0.38.1) (2026-11-28)


### Bug Fixes

* **steami:** Keep Buttons going when a pad callback raises. ([#502](https://github.com/steamicc/micropython-steami-lib/issues/502)) ([ea50e9e](https://github.com/steamicc/micropython-steami-lib/commit/ea50e9e7bf07e82180aef7cfa64b4e6385cc2da9)), closes [#498](https://github.com/steamicc/micropython-steami-lib/issues/498) [#501](https://github.com/steamicc/micropython-steami-lib/issues/501)

# [0.38.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.37.0...v0.38.0) (2026-11-28)


### Features

* **steami:** Catch button taps made between two calls, as in Arduino. ([#498](https://github.com/steamicc/micropython-steami-lib/issues/498)) ([ad9ab0a](https://github.com/steamicc/micropython-steami-lib/commit/ad9ab0adc234b607a25a93efc1919ac420e13a8a)), closes [#497](https://github.com/steamicc/micropython-steami-lib/issues/497)

# [0.37.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.36.1...v0.37.0) (2026-11-28)


### Features

* **steami:** Add tone(), no_tone() and the expander pad constants. ([#496](https://github.com/steamicc/micropython-steami-lib/issues/496)) ([a06fe15](https://github.com/steamicc/micropython-steami-lib/commit/a06fe15eff7ed3c0e989dd2d92f66e3bf2b6e896)), closes [#494](https://github.com/steamicc/micropython-steami-lib/issues/494) [#494](https://github.com/steamicc/micropython-steami-lib/issues/494)

## [0.36.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.36.0...v0.36.1) (2026-11-28)

# [0.36.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.35.0...v0.36.0) (2026-11-28)


### Features

* Port the driver examples that draw on the SSD1327 to steami.Screen. ([#487](https://github.com/steamicc/micropython-steami-lib/issues/487)) ([b4f5bfa](https://github.com/steamicc/micropython-steami-lib/commit/b4f5bfa0de292ad642a72dde10208f996a82e45f)), closes [#475](https://github.com/steamicc/micropython-steami-lib/issues/475)

# [0.35.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.34.0...v0.35.0) (2026-11-28)


### Features

* **steami_screen:** Turn the compass rose so the needle shows north. ([#484](https://github.com/steamicc/micropython-steami-lib/issues/484)) ([e6b961a](https://github.com/steamicc/micropython-steami-lib/commit/e6b961afeee924869f0cf87600382bb9ad206d92)), closes [#434](https://github.com/steamicc/micropython-steami-lib/issues/434) [#435](https://github.com/steamicc/micropython-steami-lib/issues/435) [#483](https://github.com/steamicc/micropython-steami-lib/issues/483) [#436](https://github.com/steamicc/micropython-steami-lib/issues/436)

# [0.34.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.33.0...v0.34.0) (2026-11-28)


### Features

* **steami_screen:** Keep widgets readable in grey on the SSD1327. ([#485](https://github.com/steamicc/micropython-steami-lib/issues/485)) ([56227df](https://github.com/steamicc/micropython-steami-lib/commit/56227df8159ef62ec071e5cc7d52a4617543ce87)), closes [#437](https://github.com/steamicc/micropython-steami-lib/issues/437)
* **steami:** Add Color.rgb() and Steami.schematic_index() as in Arduino. ([#492](https://github.com/steamicc/micropython-steami-lib/issues/492)) ([4a85bb7](https://github.com/steamicc/micropython-steami-lib/commit/4a85bb7a32f1c8d399f16c353b3b6fca28504dae))

# [0.33.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.32.5...v0.33.0) (2026-11-28)


### Bug Fixes

* Derive driver exceptions from OSError. ([#490](https://github.com/steamicc/micropython-steami-lib/issues/490)) ([2847d3e](https://github.com/steamicc/micropython-steami-lib/commit/2847d3e2a4f60d2999acaf2ea96c209fab533c15)), closes [#44](https://github.com/steamicc/micropython-steami-lib/issues/44) [#319](https://github.com/steamicc/micropython-steami-lib/issues/319) [#319](https://github.com/steamicc/micropython-steami-lib/issues/319) [#320](https://github.com/steamicc/micropython-steami-lib/issues/320) [#320](https://github.com/steamicc/micropython-steami-lib/issues/320)
* **wsen-hids:** Read one-shot data through continuous mode. ([#486](https://github.com/steamicc/micropython-steami-lib/issues/486)) ([41796bd](https://github.com/steamicc/micropython-steami-lib/commit/41796bd84d1a929ff63ad07700a0bd01cf59b065))


### Features

* Align BME280.altitude() and the temperature calibration with Arduino. ([#489](https://github.com/steamicc/micropython-steami-lib/issues/489)) ([2ad8065](https://github.com/steamicc/micropython-steami-lib/commit/2ad806565e465e240973bd4b1339147c24aba8fe)), closes [#488](https://github.com/steamicc/micropython-steami-lib/issues/488)

## [0.32.5](https://github.com/steamicc/micropython-steami-lib/compare/v0.32.4...v0.32.5) (2026-11-28)


### Bug Fixes

* **steami_screen:** Never crash a widget on NaN or infinity. ([#483](https://github.com/steamicc/micropython-steami-lib/issues/483)) ([861649a](https://github.com/steamicc/micropython-steami-lib/commit/861649a8ca7a491c964ca8d7990a7dee11283275)), closes [#482](https://github.com/steamicc/micropython-steami-lib/issues/482)

## [0.32.4](https://github.com/steamicc/micropython-steami-lib/compare/v0.32.3...v0.32.4) (2026-11-28)


### Bug Fixes

* **steami_screen:** Centre value() on the 128 px screen. ([#481](https://github.com/steamicc/micropython-steami-lib/issues/481)) ([369b814](https://github.com/steamicc/micropython-steami-lib/commit/369b8145042310464938aac486bdde49fc008a3e)), closes [#351](https://github.com/steamicc/micropython-steami-lib/issues/351)

## [0.32.3](https://github.com/steamicc/micropython-steami-lib/compare/v0.32.2...v0.32.3) (2026-11-28)


### Bug Fixes

* **bme280:** Apply the humidity >> 14 to the second factor only. ([#479](https://github.com/steamicc/micropython-steami-lib/issues/479)) ([429efc8](https://github.com/steamicc/micropython-steami-lib/commit/429efc89389a64522e95f13990a22b016b541be7)), closes [#476](https://github.com/steamicc/micropython-steami-lib/issues/476)

## [0.32.2](https://github.com/steamicc/micropython-steami-lib/compare/v0.32.1...v0.32.2) (2026-11-28)

## [0.32.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.32.0...v0.32.1) (2026-11-28)


### Bug Fixes

* **steami_screen:** Smooth the heading of the compass demo. ([#477](https://github.com/steamicc/micropython-steami-lib/issues/477)) ([b2c0855](https://github.com/steamicc/micropython-steami-lib/commit/b2c08559a6b1a3e54a74cd202540f3fbca9a1d6d)), closes [#371](https://github.com/steamicc/micropython-steami-lib/issues/371)

# [0.32.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.31.3...v0.32.0) (2026-11-28)


### Features

* **bme280:** Add two-point temperature calibration methods. ([#469](https://github.com/steamicc/micropython-steami-lib/issues/469)) ([c1ed3af](https://github.com/steamicc/micropython-steami-lib/commit/c1ed3af48cd97d7e22e37a0c197074e76f35f4ef))

## [0.31.3](https://github.com/steamicc/micropython-steami-lib/compare/v0.31.2...v0.31.3) (2026-11-27)


### Bug Fixes

* **steami_screen:** Finish the follow-ups of the V1c screen. ([#468](https://github.com/steamicc/micropython-steami-lib/issues/468)) ([fc834ea](https://github.com/steamicc/micropython-steami-lib/commit/fc834ea2dd169dd8b8ed3e3552876666dedada43)), closes [#456](https://github.com/steamicc/micropython-steami-lib/issues/456)

## [0.31.2](https://github.com/steamicc/micropython-steami-lib/compare/v0.31.1...v0.31.2) (2026-11-27)


### Bug Fixes

* **mcp23009e:** Report every D-pad edge in order, with its level. ([#466](https://github.com/steamicc/micropython-steami-lib/issues/466)) ([3d295d4](https://github.com/steamicc/micropython-steami-lib/commit/3d295d429e7c851964275270734e584dd39f4dc7)), closes [#465](https://github.com/steamicc/micropython-steami-lib/issues/465) [#465](https://github.com/steamicc/micropython-steami-lib/issues/465) [#465](https://github.com/steamicc/micropython-steami-lib/issues/465)

## [0.31.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.31.0...v0.31.1) (2026-11-27)


### Bug Fixes

* **steami_screen:** Show -- in graph() when there is no value to show. ([#464](https://github.com/steamicc/micropython-steami-lib/issues/464)) ([a4219a4](https://github.com/steamicc/micropython-steami-lib/commit/a4219a49fcb08048c63e62703d22e82ba221f4b9)), closes [#463](https://github.com/steamicc/micropython-steami-lib/issues/463)

# [0.31.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.30.2...v0.31.0) (2026-11-27)


### Features

* **steami_screen:** Draw the V1c text with the Spleen fonts. ([#462](https://github.com/steamicc/micropython-steami-lib/issues/462)) ([a2d4625](https://github.com/steamicc/micropython-steami-lib/commit/a2d4625232bcd0955e3ddb1b6dc4a48d09aa3249))

## [0.30.2](https://github.com/steamicc/micropython-steami-lib/compare/v0.30.1...v0.30.2) (2026-11-27)

## [0.30.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.30.0...v0.30.1) (2026-11-27)

# [0.30.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.29.0...v0.30.0) (2026-11-27)


### Features

* **steami_screen:** Add the V1c GC9A01 screen and steami.Screen. ([#454](https://github.com/steamicc/micropython-steami-lib/issues/454)) ([dfcea46](https://github.com/steamicc/micropython-steami-lib/commit/dfcea46f7f56b54285933b24e2d67bde322378e6)), closes [#368](https://github.com/steamicc/micropython-steami-lib/issues/368)

# [0.29.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.28.2...v0.29.0) (2026-11-26)


### Features

* **steami:** Expose the release version in the firmware. ([#453](https://github.com/steamicc/micropython-steami-lib/issues/453)) ([12a4ce0](https://github.com/steamicc/micropython-steami-lib/commit/12a4ce086899d3758ddb9d8f2c7e92c28fd0d13d)), closes [#452](https://github.com/steamicc/micropython-steami-lib/issues/452)

## [0.28.2](https://github.com/steamicc/micropython-steami-lib/compare/v0.28.1...v0.28.2) (2026-11-26)


### Bug Fixes

* **tooling:** Move the .not-frozen marker from steami to hts221. ([#451](https://github.com/steamicc/micropython-steami-lib/issues/451)) ([debca63](https://github.com/steamicc/micropython-steami-lib/commit/debca6301e72cabed3f6894cc57acb4a6266d184)), closes [#450](https://github.com/steamicc/micropython-steami-lib/issues/450)

## [0.28.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.28.0...v0.28.1) (2026-11-26)


### Bug Fixes

* **steami:** Wait for a sample at the new accelerometer range. ([#449](https://github.com/steamicc/micropython-steami-lib/issues/449)) ([d2f6b6b](https://github.com/steamicc/micropython-steami-lib/commit/d2f6b6baacdad5255d02f34bd0c5d1e1ff8626bd)), closes [#448](https://github.com/steamicc/micropython-steami-lib/issues/448)

# [0.28.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.27.3...v0.28.0) (2026-11-26)


### Features

* **steami:** Add board detection and function classes. ([#447](https://github.com/steamicc/micropython-steami-lib/issues/447)) ([6d34fbd](https://github.com/steamicc/micropython-steami-lib/commit/6d34fbd7bc1365b24f28c125a36d0f4bba74bd60))

## [0.27.3](https://github.com/steamicc/micropython-steami-lib/compare/v0.27.2...v0.27.3) (2026-11-26)

## [0.27.2](https://github.com/steamicc/micropython-steami-lib/compare/v0.27.1...v0.27.2) (2026-11-26)


### Bug Fixes

* **ci:** Attach the firmware to a draft release, then publish it. ([#440](https://github.com/steamicc/micropython-steami-lib/issues/440)) ([ad7c787](https://github.com/steamicc/micropython-steami-lib/commit/ad7c7878ba38b66d55b28d93a655935dde006a62)), closes [#439](https://github.com/steamicc/micropython-steami-lib/issues/439)

## [0.27.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.27.0...v0.27.1) (2026-11-25)


### Bug Fixes

* **lis2mdl:** Make the flat heading clockwise from north. ([#435](https://github.com/steamicc/micropython-steami-lib/issues/435)) ([3684706](https://github.com/steamicc/micropython-steami-lib/commit/36847065fec35134ba79ffa2786b01cb867c1fcf)), closes [#434](https://github.com/steamicc/micropython-steami-lib/issues/434)

# [0.27.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.26.0...v0.27.0) (2026-11-25)


### Features

* **steami_config:** Add the bme calibration key for the BME280. ([#433](https://github.com/steamicc/micropython-steami-lib/issues/433)) ([f882e6f](https://github.com/steamicc/micropython-steami-lib/commit/f882e6fdc9a2a24e61e13d6c4c0c66ebd07f0b4e))

# [0.26.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.25.1...v0.26.0) (2026-09-29)


### Features

* **ssd1327:** Add blink animation example with framebuf scaling ([#420](https://github.com/steamicc/micropython-steami-lib/issues/420)). ([476c4a5](https://github.com/steamicc/micropython-steami-lib/commit/476c4a5b15f4b3abc9c4416bcd00cf244dae0945))

## [0.25.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.25.0...v0.25.1) (2026-09-29)


### Bug Fixes

* **steami_screen:** Improve gauge reactivity and readability ([#421](https://github.com/steamicc/micropython-steami-lib/issues/421)). ([927e96b](https://github.com/steamicc/micropython-steami-lib/commit/927e96b3e7f032378342cb269bd1b96bf90aa1f4))

# [0.25.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.24.1...v0.25.0) (2026-09-23)


### Features

* **ism330dl:** Add Tetris example with accelerometer tilt controls ([#423](https://github.com/steamicc/micropython-steami-lib/issues/423)). ([fa2ce7a](https://github.com/steamicc/micropython-steami-lib/commit/fa2ce7a1f7891ada5c9f1d623e26150c4f68ad11))

## [0.24.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.24.0...v0.24.1) (2026-09-23)

# [0.24.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.23.2...v0.24.0) (2026-09-21)


### Features

* **bq27441:** Add clear error when battery is not connected. ([#429](https://github.com/steamicc/micropython-steami-lib/issues/429)) ([0132c28](https://github.com/steamicc/micropython-steami-lib/commit/0132c2849ab9d11ec09aa2ebbbd2a3af43667d44))

## [0.23.2](https://github.com/steamicc/micropython-steami-lib/compare/v0.23.1...v0.23.2) (2026-04-27)

## [0.23.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.23.0...v0.23.1) (2026-04-16)

# [0.23.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.22.0...v0.23.0) (2026-04-16)


### Features

* **bq27441:** Add battery pet (tamagotchi) example with OLED. ([#399](https://github.com/steamicc/micropython-steami-lib/issues/399)) ([190354f](https://github.com/steamicc/micropython-steami-lib/commit/190354fbf0c7f862add6bafcd47ef79373097ee7))

# [0.22.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.21.0...v0.22.0) (2026-04-16)


### Features

* **wsen-pads:** Climate Station example with OLED Display. ([#373](https://github.com/steamicc/micropython-steami-lib/issues/373)) ([e9d5539](https://github.com/steamicc/micropython-steami-lib/commit/e9d5539b1fff0711be97d7a8c0f416a401ff27c3))

# [0.21.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.20.3...v0.21.0) (2026-04-16)


### Features

* **ism330dl:** Add maze game example with OLED and accelerometer. ([#390](https://github.com/steamicc/micropython-steami-lib/issues/390)) ([5552b5c](https://github.com/steamicc/micropython-steami-lib/commit/5552b5c1f66f20b0cb4df311ae70838396578a8e))

## [0.20.3](https://github.com/steamicc/micropython-steami-lib/compare/v0.20.2...v0.20.3) (2026-04-16)

## [0.20.2](https://github.com/steamicc/micropython-steami-lib/compare/v0.20.1...v0.20.2) (2026-04-16)


### Bug Fixes

* **steami_screen:** Improve text scaling using pixel-by-pixel framebuf. ([#398](https://github.com/steamicc/micropython-steami-lib/issues/398)) ([16386ea](https://github.com/steamicc/micropython-steami-lib/commit/16386eafc6555eb3fcd23449995a5a42f8942322))

## [0.20.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.20.0...v0.20.1) (2026-04-16)

# [0.20.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.19.0...v0.20.0) (2026-04-16)


### Features

* **ism330dl:** Add OLED spirit level example. ([#376](https://github.com/steamicc/micropython-steami-lib/issues/376)) ([6c25021](https://github.com/steamicc/micropython-steami-lib/commit/6c25021badb5144f713f33b3a9b1fc4d935eb82e))

# [0.19.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.18.0...v0.19.0) (2026-04-16)


### Features

* **apds9960:** Add OLED color lamp example. ([#372](https://github.com/steamicc/micropython-steami-lib/issues/372)) ([0f1546b](https://github.com/steamicc/micropython-steami-lib/commit/0f1546b83d41f24cbd813399db88d19d2279a7d1))

# [0.18.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.17.0...v0.18.0) (2026-04-16)


### Features

* **apds9960:** Add pentatonic light theremin example. ([#367](https://github.com/steamicc/micropython-steami-lib/issues/367)) ([5ab80bf](https://github.com/steamicc/micropython-steami-lib/commit/5ab80bf36a3913c1963b5458e495e834b7c44a31))

# [0.17.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.16.9...v0.17.0) (2026-04-16)


### Features

* **lis2mdl:** Add OLED digital compass example. ([#362](https://github.com/steamicc/micropython-steami-lib/issues/362)) ([64ba19a](https://github.com/steamicc/micropython-steami-lib/commit/64ba19a1c35e047aeb5b51d5649d768b181401c7))

## [0.16.9](https://github.com/steamicc/micropython-steami-lib/compare/v0.16.8...v0.16.9) (2026-04-14)

## [0.16.8](https://github.com/steamicc/micropython-steami-lib/compare/v0.16.7...v0.16.8) (2026-04-14)

## [0.16.7](https://github.com/steamicc/micropython-steami-lib/compare/v0.16.6...v0.16.7) (2026-04-13)

## [0.16.6](https://github.com/steamicc/micropython-steami-lib/compare/v0.16.5...v0.16.6) (2026-04-13)

## [0.16.5](https://github.com/steamicc/micropython-steami-lib/compare/v0.16.4...v0.16.5) (2026-04-13)


### Bug Fixes

* Bump lodash and lodash-es to 4.18 to address dependabot alerts. ([#385](https://github.com/steamicc/micropython-steami-lib/issues/385)) ([f867a08](https://github.com/steamicc/micropython-steami-lib/commit/f867a08705b7b6c6d79926790b7772544a3a90a8))

## [0.16.4](https://github.com/steamicc/micropython-steami-lib/compare/v0.16.3...v0.16.4) (2026-04-13)

## [0.16.3](https://github.com/steamicc/micropython-steami-lib/compare/v0.16.2...v0.16.3) (2026-04-13)

## [0.16.2](https://github.com/steamicc/micropython-steami-lib/compare/v0.16.1...v0.16.2) (2026-04-13)


### Bug Fixes

* Force frozen rebuild and switch deploy to pyOCD. ([#379](https://github.com/steamicc/micropython-steami-lib/issues/379)) ([4004540](https://github.com/steamicc/micropython-steami-lib/commit/4004540bc24961579abcad2adf155f66d5017ff7))

## [0.16.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.16.0...v0.16.1) (2026-04-10)

# [0.16.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.15.0...v0.16.0) (2026-04-10)


### Features

* **steami_screen:** Add examples and fix value/gauge/arc rendering. ([#350](https://github.com/steamicc/micropython-steami-lib/issues/350)) ([b333c4f](https://github.com/steamicc/micropython-steami-lib/commit/b333c4feed9da1346b5a027aa8acbaa3495bc6e6))

# [0.15.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.14.0...v0.15.0) (2026-04-10)


### Features

* **steami_screen:** Add SSD1327 display wrapper. ([#355](https://github.com/steamicc/micropython-steami-lib/issues/355)) ([0d1494b](https://github.com/steamicc/micropython-steami-lib/commit/0d1494b6230d155e275bcdc564263ba60f0ac2f4))

# [0.14.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.13.3...v0.14.0) (2026-04-10)


### Features

* **steami_screen:** Add steami_screen widget library. ([#354](https://github.com/steamicc/micropython-steami-lib/issues/354)) ([737f8de](https://github.com/steamicc/micropython-steami-lib/commit/737f8dee6e74bc38403354eeb97f10cfecc28898))

## [0.13.3](https://github.com/steamicc/micropython-steami-lib/compare/v0.13.2...v0.13.3) (2026-04-10)

## [0.13.2](https://github.com/steamicc/micropython-steami-lib/compare/v0.13.1...v0.13.2) (2026-04-09)

## [0.13.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.13.0...v0.13.1) (2026-04-09)


### Bug Fixes

* Add daplink_bridge and bme280 to firmware and fix list-frozen. ([#359](https://github.com/steamicc/micropython-steami-lib/issues/359)) ([cd73454](https://github.com/steamicc/micropython-steami-lib/commit/cd734545884db9ad924bfda8e5185db31bb2b616))

# [0.13.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.12.1...v0.13.0) (2026-04-09)


### Features

* **steami_config:** Update show_config example with all config features. ([#353](https://github.com/steamicc/micropython-steami-lib/issues/353)) ([304f6a2](https://github.com/steamicc/micropython-steami-lib/commit/304f6a28d10520db8e9824353e58a948d4982b56))

## [0.12.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.12.0...v0.12.1) (2026-04-09)

# [0.12.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.11.1...v0.12.0) (2026-04-01)


### Features

* **vl53l1x:** Add radar screen example with OLED. ([#345](https://github.com/steamicc/micropython-steami-lib/issues/345)) ([e6871c3](https://github.com/steamicc/micropython-steami-lib/commit/e6871c313ef4df9d6ce64245dcb9189a9be9af3f))

## [0.11.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.11.0...v0.11.1) (2026-03-30)

# [0.11.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.10.0...v0.11.0) (2026-03-30)


### Features

* **vl53l1x:** Add proximity alert example with buzzer. ([#337](https://github.com/steamicc/micropython-steami-lib/issues/337)) ([01d1206](https://github.com/steamicc/micropython-steami-lib/commit/01d1206d17c4fa009c49cf9fa451183a2fb4feed))

# [0.10.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.9.0...v0.10.0) (2026-03-30)


### Features

* **bme280:** Add measurement time estimation from oversampling config ([#324](https://github.com/steamicc/micropython-steami-lib/issues/324)) ([5d36b59](https://github.com/steamicc/micropython-steami-lib/commit/5d36b59ef8b5f88fd10fd9de98d17e473d0035c4))

# [0.9.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.8.0...v0.9.0) (2026-03-30)


### Features

* **bme280:** Add dew point calculation using Magnus formula ([#322](https://github.com/steamicc/micropython-steami-lib/issues/322)) ([8e730ad](https://github.com/steamicc/micropython-steami-lib/commit/8e730adcbec51b5a018304d941472053f219914b))

# [0.8.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.7.0...v0.8.0) (2026-03-30)


### Features

* **bme280:** Add altitude computation and sea-level pressure ([#321](https://github.com/steamicc/micropython-steami-lib/issues/321)) ([43625d9](https://github.com/steamicc/micropython-steami-lib/commit/43625d92202fed0c8c0783cfdf18403718aee9ba))

# [0.7.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.6.0...v0.7.0) (2026-03-29)


### Features

* **bme280:** Implement _ensure_data() auto-trigger pattern ([#318](https://github.com/steamicc/micropython-steami-lib/issues/318)) ([a0d344d](https://github.com/steamicc/micropython-steami-lib/commit/a0d344de37fb5eddcaae27bb6ef9f8593db8634b))

# [0.6.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.5.0...v0.6.0) (2026-03-29)


### Features

* **bme280:** Add measurement modes and sensor configuration ([#313](https://github.com/steamicc/micropython-steami-lib/issues/313)) ([2af3fd9](https://github.com/steamicc/micropython-steami-lib/commit/2af3fd9ab0339fc48a3cbd83866b8c007823c371))

# [0.5.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.4.0...v0.5.0) (2026-03-29)


### Features

* **bme280:** Add compensated temperature, pressure, humidity readings ([#312](https://github.com/steamicc/micropython-steami-lib/issues/312)) ([f18aeaf](https://github.com/steamicc/micropython-steami-lib/commit/f18aeaf2d23fb4ac7079f49b438c857310a4b309))

# [0.4.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.3.0...v0.4.0) (2026-03-29)


### Features

* **bme280:** Read factory calibration trimming parameters. ([#309](https://github.com/steamicc/micropython-steami-lib/issues/309)) ([91d9016](https://github.com/steamicc/micropython-steami-lib/commit/91d901693c80edcfc16c51446469a1eebee05978))

# [0.3.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.2.7...v0.3.0) (2026-03-29)


### Features

* **bme280:** Create module skeleton with const.py and device ID check. ([#308](https://github.com/steamicc/micropython-steami-lib/issues/308)) ([3c7a99d](https://github.com/steamicc/micropython-steami-lib/commit/3c7a99d64fff761e672a850bc3e60f8e920ad478))

## [0.2.7](https://github.com/steamicc/micropython-steami-lib/compare/v0.2.6...v0.2.7) (2026-03-28)

## [0.2.6](https://github.com/steamicc/micropython-steami-lib/compare/v0.2.5...v0.2.6) (2026-03-28)

## [0.2.5](https://github.com/steamicc/micropython-steami-lib/compare/v0.2.4...v0.2.5) (2026-03-28)

## [0.2.4](https://github.com/steamicc/micropython-steami-lib/compare/v0.2.3...v0.2.4) (2026-03-28)

## [0.2.3](https://github.com/steamicc/micropython-steami-lib/compare/v0.2.2...v0.2.3) (2026-03-28)

## [0.2.2](https://github.com/steamicc/micropython-steami-lib/compare/v0.2.1...v0.2.2) (2026-03-28)

## [0.2.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.2.0...v0.2.1) (2026-03-28)


### Bug Fixes

* Fix publishCmd template conflict with lodash interpolation. ([e3a0c33](https://github.com/steamicc/micropython-steami-lib/commit/e3a0c3338369250c8bd8051dd7a61e8c4295b57a))

# [0.2.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.1.5...v0.2.0) (2026-03-28)


### Features

* Include firmware assets in GitHub releases. ([c81e73c](https://github.com/steamicc/micropython-steami-lib/commit/c81e73cf2933bae0aece6856ca5bc3ce6c848acf))

## [0.1.5](https://github.com/steamicc/micropython-steami-lib/compare/v0.1.4...v0.1.5) (2026-03-28)

## [0.1.4](https://github.com/steamicc/micropython-steami-lib/compare/v0.1.3...v0.1.4) (2026-03-28)


### Bug Fixes

* **bq27441:** Harmonize temperature() return value with project convention. ([#274](https://github.com/steamicc/micropython-steami-lib/issues/274)) ([ac3f14d](https://github.com/steamicc/micropython-steami-lib/commit/ac3f14dc5c8f27bdad30f7be381b314be22e2af2))

## [0.1.3](https://github.com/steamicc/micropython-steami-lib/compare/v0.1.2...v0.1.3) (2026-03-28)


### Bug Fixes

* **examples:** Migrate buzzer tone() to hardware PWM Timer. ([#273](https://github.com/steamicc/micropython-steami-lib/issues/273)) ([54a46e2](https://github.com/steamicc/micropython-steami-lib/commit/54a46e2c1fc674aa4496e3245d4a88c9d3a63967))

## [0.1.2](https://github.com/steamicc/micropython-steami-lib/compare/v0.1.1...v0.1.2) (2026-03-26)


### Bug Fixes

* **steami_config:** Simplify calibrate_temperature for frozen drivers. ([#249](https://github.com/steamicc/micropython-steami-lib/issues/249)) ([81f9588](https://github.com/steamicc/micropython-steami-lib/commit/81f958882c70fa44afd95d2b47a3eb4bc2263400))

## [0.1.1](https://github.com/steamicc/micropython-steami-lib/compare/v0.1.0...v0.1.1) (2026-03-26)

# [0.1.0](https://github.com/steamicc/micropython-steami-lib/compare/v0.0.3...v0.1.0) (2026-03-25)


### Features

* **steami_config:** Add magnetometer calibration storage. ([#241](https://github.com/steamicc/micropython-steami-lib/issues/241)) ([017a40b](https://github.com/steamicc/micropython-steami-lib/commit/017a40bb91e742f8172b301faeafb21e7d85f3f1))

## [0.0.3](https://github.com/steamicc/micropython-steami-lib/compare/v0.0.2...v0.0.3) (2026-03-25)


### Bug Fixes

* **wsen-hids:** Restore sensor config after power cycle. ([#240](https://github.com/steamicc/micropython-steami-lib/issues/240)) ([56e5d39](https://github.com/steamicc/micropython-steami-lib/commit/56e5d39553eeba3439906340fbb255fc64c23cf7))

## [0.0.2](https://github.com/steamicc/micropython-steami-lib/compare/v0.0.1...v0.0.2) (2026-03-25)


### Bug Fixes

* Correct broken method calls in lis2mdl and wsen-pads examples. ([f26a055](https://github.com/steamicc/micropython-steami-lib/commit/f26a055760d4d28ebcf76f3c14029a9840e1ca60))
