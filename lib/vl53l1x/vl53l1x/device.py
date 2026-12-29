from time import sleep_ms

from micropython import const

from vl53l1x.const import (
    VL53L1X_DEVICE_ID,
    VL53L1X_I2C_DEFAULT_ADDR,
)

# Device identification
_REG_MODEL_ID = const(0x010F)

# System control
_REG_SOFT_RESET = const(0x0000)
_SOFT_RESET_ASSERT = const(0x00)
_SOFT_RESET_RELEASE = const(0x01)

# Default configuration start register
_REG_DEFAULT_CONFIG_START = const(0x2D)

# Timing. The two names below are misleading: in ST's register map, 0x0022 is
# MM_CONFIG__OUTER_OFFSET_MM and 0x001E ALGO__PART_TO_PART_RANGE_OFFSET_MM.
_REG_RESULT_OSC_CALIBRATE_VAL = const(0x0022)
_REG_RANGE_CONFIG_VCSEL_PERIOD_A = const(0x001E)

# Ranging control
_REG_SYSTEM_START = const(0x0087)
_RANGING_START = const(0x40)
_RANGING_STOP = const(0x00)

# Interrupt
_REG_GPIO_HV_MUX_CTRL = const(0x0030)
_GPIO_HV_MUX_CTRL_POLARITY = const(0x10)
_REG_GPIO_TIO_HV_STATUS = const(0x0031)
_GPIO_TIO_HV_STATUS_DATA_READY = const(0x01)
_REG_SYSTEM_INTERRUPT_CLEAR = const(0x0086)
_INTERRUPT_CLEAR = const(0x01)

# Result registers
_REG_RESULT_RANGE_STATUS = const(0x0089)
_RESULT_BLOCK_SIZE = const(17)
_RESULT_DISTANCE_MSB_OFFSET = const(13)
_RESULT_DISTANCE_LSB_OFFSET = const(14)

VL53L1X_DEFAULT_CONFIGURATION = bytes(
    [
        0x00,  # 0x2d : fast plus mode disabled (set bit 2 and 5 to 1 for 1MHz I2C)
        0x00,  # 0x2e : bit 0 if I2C pulled up at 1.8V, else set bit 0 to 1 (pull up at AVDD)
        0x00,  # 0x2f : bit 0 if GPIO pulled up at 1.8V, else set bit 0 to 1 (pull up at AVDD)
        0x01,  # 0x30 : set bit 4 to 0 for active high interrupt and 1 for active low (bits 3:0 must be 0x1)
        0x02,  # 0x31 : bit 1 = interrupt depending on the polarity
        0x00,  # 0x32 : not user-modifiable
        0x02,  # 0x33 : not user-modifiable
        0x08,  # 0x34 : not user-modifiable
        0x00,  # 0x35 : not user-modifiable
        0x08,  # 0x36 : not user-modifiable
        0x10,  # 0x37 : not user-modifiable
        0x01,  # 0x38 : not user-modifiable
        0x01,  # 0x39 : not user-modifiable
        0x00,  # 0x3a : not user-modifiable
        0x00,  # 0x3b : not user-modifiable
        0x00,  # 0x3c : not user-modifiable
        0x00,  # 0x3d : not user-modifiable
        0xFF,  # 0x3e : not user-modifiable
        0x00,  # 0x3f : not user-modifiable
        0x0F,  # 0x40 : not user-modifiable
        0x00,  # 0x41 : not user-modifiable
        0x00,  # 0x42 : not user-modifiable
        0x00,  # 0x43 : not user-modifiable
        0x00,  # 0x44 : not user-modifiable
        0x00,  # 0x45 : not user-modifiable
        0x20,  # 0x46 : interrupt configuration 0x20 = new sample ready
        0x0B,  # 0x47 : not user-modifiable
        0x00,  # 0x48 : not user-modifiable
        0x00,  # 0x49 : not user-modifiable
        0x02,  # 0x4a : not user-modifiable
        0x0A,  # 0x4b : not user-modifiable
        0x21,  # 0x4c : not user-modifiable
        0x00,  # 0x4d : not user-modifiable
        0x00,  # 0x4e : not user-modifiable
        0x05,  # 0x4f : not user-modifiable
        0x00,  # 0x50 : not user-modifiable
        0x00,  # 0x51 : not user-modifiable
        0x00,  # 0x52 : not user-modifiable
        0x00,  # 0x53 : not user-modifiable
        0xC8,  # 0x54 : not user-modifiable
        0x00,  # 0x55 : not user-modifiable
        0x00,  # 0x56 : not user-modifiable
        0x38,  # 0x57 : not user-modifiable
        0xFF,  # 0x58 : not user-modifiable
        0x01,  # 0x59 : not user-modifiable
        0x00,  # 0x5a : not user-modifiable
        0x08,  # 0x5b : not user-modifiable
        0x00,  # 0x5c : not user-modifiable
        0x00,  # 0x5d : not user-modifiable
        0x01,  # 0x5e : not user-modifiable
        0xDB,  # 0x5f : not user-modifiable
        0x0F,  # 0x60 : not user-modifiable
        0x01,  # 0x61 : not user-modifiable
        0xF1,  # 0x62 : not user-modifiable
        0x0D,  # 0x63 : not user-modifiable
        0x01,  # 0x64 : Sigma threshold MSB (mm in 14.2 format for MSB+LSB), default value 90 mm
        0x68,  # 0x65 : Sigma threshold LSB
        0x00,  # 0x66 : Min count Rate MSB (MCPS in 9.7 format for MSB+LSB)
        0x80,  # 0x67 : Min count Rate LSB
        0x08,  # 0x68 : not user-modifiable
        0xB8,  # 0x69 : not user-modifiable
        0x00,  # 0x6a : not user-modifiable
        0x00,  # 0x6b : not user-modifiable
        0x00,  # 0x6c : Intermeasurement period MSB, 32 bits register
        0x00,  # 0x6d : Intermeasurement period
        0x0F,  # 0x6e : Intermeasurement period
        0x89,  # 0x6f : Intermeasurement period LSB
        0x00,  # 0x70 : not user-modifiable
        0x00,  # 0x71 : not user-modifiable
        0x00,  # 0x72 : distance threshold high MSB (in mm, MSB+LSB)
        0x00,  # 0x73 : distance threshold high LSB
        0x00,  # 0x74 : distance threshold low MSB (in mm, MSB+LSB)
        0x00,  # 0x75 : distance threshold low LSB
        0x00,  # 0x76 : not user-modifiable
        0x01,  # 0x77 : not user-modifiable
        0x0F,  # 0x78 : not user-modifiable
        0x0D,  # 0x79 : not user-modifiable
        0x0E,  # 0x7a : not user-modifiable
        0x0E,  # 0x7b : not user-modifiable
        0x00,  # 0x7c : not user-modifiable
        0x00,  # 0x7d : not user-modifiable
        0x02,  # 0x7e : not user-modifiable
        0xC7,  # 0x7f : ROI center
        0xFF,  # 0x80 : XY ROI (X=Width, Y=Height)
        0x9B,  # 0x81 : not user-modifiable
        0x00,  # 0x82 : not user-modifiable
        0x00,  # 0x83 : not user-modifiable
        0x00,  # 0x84 : not user-modifiable
        0x01,  # 0x85 : not user-modifiable
        0x01,  # 0x86 : clear interrupt
        0x40,  # 0x87 : start ranging, put 0x40 for automatic start after init
    ]
)

# Registers of set_continuous(). Here and not in const.py: an underscored const()
# takes no room in the firmware, whose flash is nearly full.
_REG_VHV_TIMEOUT_LOOP_BOUND = const(0x0008)
_REG_VHV_START = const(0x000B)  # no name in ST's driver
_REG_PHASECAL_TIMEOUT = const(0x004B)
_REG_RANGE_TIMEOUT_A = const(0x005E)  # A (2 bytes), VCSEL period A, B (2 bytes), VCSEL period B
_REG_VALID_PHASE_HIGH = const(0x0069)
_REG_INTERMEASUREMENT_PERIOD = const(0x006C)
_REG_SD_CONFIG_WOI = const(0x0078)  # 2 bytes, then the initial phase, 2 bytes
_REG_OSC_CALIBRATE_VAL = const(0x00DE)

_MAX_PERIOD_MS = const(1000)

# The values below and those of set_continuous() come from VL53L1X_api.c of the
# VL53L1X ULD driver of STMicroelectronics (VL53L1X_SetTimingBudgetInMs() and
# VL53L1X_SetDistanceMode()), dual licensed, used here under the BSD license:
#
# Copyright (c) 2017, STMicroelectronics - All Rights Reserved
#
# License terms: BSD 3-clause "New" or "Revised" License.
#
# Redistribution and use in source and binary forms, with or without
# modification, are permitted provided that the following conditions are met:
#
# 1. Redistributions of source code must retain the above copyright notice, this
# list of conditions and the following disclaimer.
#
# 2. Redistributions in binary form must reproduce the above copyright notice,
# this list of conditions and the following disclaimer in the documentation
# and/or other materials provided with the distribution.
#
# 3. Neither the name of the copyright holder nor the names of its contributors
# may be used to endorse or promote products derived from this software
# without specific prior written permission.
#
# THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
# AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
# IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
# DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
# FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
# DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
# SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
# CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
# OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
# OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
_BUDGETS_MS = (15, 20, 33, 50, 100, 200, 500)
# Range timeouts A and B, 4 bytes per budget: long mode (no 15 ms), then short mode.
_TIMEOUTS = (
    b"\x00\x00\x00\x00\x00\x1e\x00\x22\x00\x60\x00\x6e\x00\xad\x00\xc6"
    b"\x01\xcc\x01\xea\x02\xd9\x02\xf8\x04\x8f\x04\xa4"
    b"\x00\x1d\x00\x27\x00\x51\x00\x6e\x00\xd6\x00\x6e\x01\xae\x01\xe8"
    b"\x02\xe1\x03\x88\x03\xe1\x04\x96\x05\x91\x05\xc1"
)


class VL53L1X(object):
    def __init__(self, i2c: "I2C", address: int = VL53L1X_I2C_DEFAULT_ADDR) -> None:
        self.i2c = i2c
        self.address = address
        self._range_status = 255
        self.reset()
        sleep_ms(1)
        if self.device_id() != VL53L1X_DEVICE_ID:
            raise OSError("VL53L1X not found: wrong model ID, check wiring")
        # Write default configuration
        self.i2c.writeto_mem(
            self.address,
            _REG_DEFAULT_CONFIG_START,
            VL53L1X_DEFAULT_CONFIGURATION,
            addrsize=16,
        )
        # Adjust timing; assumes MM1 and MM2 are disabled
        self._write_reg16(
            _REG_RANGE_CONFIG_VCSEL_PERIOD_A,
            self._read_reg16(_REG_RESULT_OSC_CALIBRATE_VAL) * 4,
        )
        sleep_ms(200)

    def _write_reg(self, reg, value):
        return self.i2c.writeto_mem(self.address, reg, bytes([value]), addrsize=16)

    def _write_reg16(self, reg, value):
        return self.i2c.writeto_mem(
            self.address, reg, bytes([(value >> 8) & 0xFF, value & 0xFF]), addrsize=16
        )

    def _read_reg(self, reg):
        return self.i2c.readfrom_mem(self.address, reg, 1, addrsize=16)[0]

    def _read_reg16(self, reg):
        data = self.i2c.readfrom_mem(self.address, reg, 2, addrsize=16)
        return (data[0] << 8) + data[1]

    def device_id(self) -> int:
        return self._read_reg16(_REG_MODEL_ID)

    def reset(self) -> None:
        self._continuous = self._running = False
        self._budget_ms = 100  # time of a measure of the default configuration
        self._write_reg(_REG_SOFT_RESET, _SOFT_RESET_ASSERT)
        sleep_ms(100)
        self._write_reg(_REG_SOFT_RESET, _SOFT_RESET_RELEASE)

    def power_off(self) -> None:
        self._continuous = self._running = False
        self._write_reg(_REG_SOFT_RESET, _SOFT_RESET_ASSERT)

    def power_on(self) -> None:
        self._write_reg(_REG_SOFT_RESET, _SOFT_RESET_RELEASE)
        sleep_ms(1)

    def start_ranging(self) -> None:
        self._write_reg(_REG_SYSTEM_START, _RANGING_START)
        self._running = self._continuous

    def stop_ranging(self) -> None:
        self._write_reg(_REG_SYSTEM_START, _RANGING_STOP)
        self._running = False

    def set_continuous(
        self,
        budget_ms: "Vl53l1xBudget" = 100,
        period_ms: "int | None" = None,
        mode: "Vl53l1xMode" = "long",
    ) -> None:
        """Measure without stopping, one distance every period_ms: read() waits for the next one.

        budget_ms is the time of one measure: longer is steadier and sees farther.
        "short" sees up to about 1.3 m but stands bright light better, and is the
        only mode with 15 ms. period_ms goes from budget_ms to 1000; None gives
        budget_ms + 5. Lasts until reset() or power_off(): the sensor then needs a
        new VL53L1X object before another set_continuous().
        """
        # Phase calibration timeout, VCSEL periods A and B, valid phase, SD windows and phases
        setup = {
            "long": b"\x0a\x0f\x0d\xb8\x0f\x0d\x0e\x0e",
            "short": b"\x14\x07\x05\x38\x07\x05\x06\x06",
        }.get(mode)
        if setup is None:
            raise ValueError("mode must be 'short' or 'long'")
        if budget_ms not in _BUDGETS_MS or (budget_ms == 15 and mode == "long"):
            raise ValueError("budget_ms must be 20, 33, 50, 100, 200, 500 or, in short mode, 15")
        if period_ms is None:
            period_ms = budget_ms + 5
        period_ms = int(period_ms)  # 1000 / rate is a float
        if not budget_ms <= period_ms <= _MAX_PERIOD_MS:
            raise ValueError("period_ms must be budget_ms to 1000")
        i = 4 * _BUDGETS_MS.index(budget_ms) + (28 if mode == "short" else 0)
        self.stop_ranging()
        # The measure in progress may end all the same: it would be the first distance given.
        sleep_ms(self._budget_ms + 10)
        self._budget_ms = budget_ms
        # End of VL53L1X_SensorInit(): shorter voltage calibration, from the
        # previous one (the constructor has let the sensor make a first measure)
        self._write_reg(_REG_VHV_TIMEOUT_LOOP_BOUND, 0x09)
        self._write_reg(_REG_VHV_START, 0)
        self._write_reg(_REG_PHASECAL_TIMEOUT, setup[0])
        self._write_reg(_REG_VALID_PHASE_HIGH, setup[3])
        for reg, data in (
            (
                _REG_RANGE_TIMEOUT_A,
                _TIMEOUTS[i : i + 2] + setup[1:2] + _TIMEOUTS[i + 2 : i + 4] + setup[2:3],
            ),
            (_REG_SD_CONFIG_WOI, setup[4:]),
            # VL53L1X_SetInterMeasurementInMs(): the clock of the period, + 7.5 %
            (
                _REG_INTERMEASUREMENT_PERIOD,
                (
                    (self._read_reg16(_REG_OSC_CALIBRATE_VAL) & 0x3FF) * period_ms * 43 // 40
                ).to_bytes(4, "big"),
            ),
        ):
            self.i2c.writeto_mem(self.address, reg, data, addrsize=16)
        self._clear_interrupt()  # a measure made with the previous settings
        self._continuous = True
        self.start_ranging()

    def data_ready(self) -> bool:
        polarity = self._read_reg(_REG_GPIO_HV_MUX_CTRL) & _GPIO_HV_MUX_CTRL_POLARITY
        ready_val = 1 if polarity == 0 else 0
        return (
            self._read_reg(_REG_GPIO_TIO_HV_STATUS) & _GPIO_TIO_HV_STATUS_DATA_READY
        ) == ready_val

    def _clear_interrupt(self):
        self._write_reg(_REG_SYSTEM_INTERRUPT_CLEAR, _INTERRUPT_CLEAR)

    def _ensure_data(self):
        if not self.data_ready():
            pause, tries = 10, 100
            if self._running:  # another start would lose the measure in progress
                pause, tries = 1, 2000  # the longest period is 1 s
            else:
                self.start_ranging()
            for _ in range(tries):
                if self.data_ready():
                    return
                sleep_ms(pause)  # not lightsleep: it slows ticks_ms and loses Ctrl-C
            raise OSError("VL53L1X data ready timeout")

    def distance_mm(self) -> int:
        """Distance in millimetres, or 0 when the measure is not valid (see range_status())."""
        self._range_status = 255
        self._ensure_data()
        data = self.i2c.readfrom_mem(
            self.address,
            _REG_RESULT_RANGE_STATUS,
            _RESULT_BLOCK_SIZE,
            addrsize=16,
        )
        raw = data[0] & 0x1F  # range status: bits 4:0 of the first byte
        if raw < 24:
            # ST code of each raw value, as VL53L1X_GetRangeStatus() of ST's ULD driver: raw 9 -> 0
            self._range_status = (
                b"\xff\xff\xff\x05\x02\x04\x01\x07\x03\x00\xff\xff"
                b"\x09\x0d\xff\xff\xff\xff\x0a\x06\xff\xff\x0b\x0c"
            )[raw]
        distance_mm = (data[_RESULT_DISTANCE_MSB_OFFSET] << 8) + data[_RESULT_DISTANCE_LSB_OFFSET]
        self._clear_interrupt()
        return distance_mm if self._range_status == 0 else 0

    def range_status(self) -> int:
        """Status of the last distance_mm(), as ST's driver numbers it.

        0 = valid, 1 = sigma failed, 2 = signal failed (no target or weak signal),
        7 = wrap-around, 255 = unknown (no measure yet, or a timeout).
        """
        return self._range_status

    def read(self) -> int:
        return self.distance_mm()
