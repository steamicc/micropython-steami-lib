"""Mock tests of the wsen-pads one-shot path against a register model (issue #805).

The static registers of tests/scenarios/wsen_pads.yaml cannot show a
sample left unread: here the model keeps P_DA and T_DA set until the
outputs are read, and ends a conversion only after some STATUS reads.
"""

import pytest

from tests.runner.executor import cleanup_driver, load_driver_mock

ADDR = 0x5D

DEVICE_ID = 0x0F
CTRL_1 = 0x10
CTRL_2 = 0x11
STATUS = 0x27
DATA_P = 0x28
DATA_T = 0x2B

ODR_MASK = 0x70
ONE_SHOT = 0x01
P_DA = 0x01
T_DA = 0x02

OLD = (900.0, 10.0)
NEW = (1013.25, 25.0)


class FakePADS:
    """Register model of the WSEN-PADS, seen as an I2C bus."""

    def __init__(self, conversion_polls=3):
        self.regs = bytearray(0x40)
        self.regs[DEVICE_ID] = 0xB3
        self.conversion_polls = conversion_polls  # None: never converts
        self._polls_left = None

    def store(self, sample):
        """End a conversion: new outputs, ready bits set."""
        pressure, temperature = sample
        self.regs[DATA_P : DATA_P + 3] = int(pressure * 4096).to_bytes(3, "little")
        self.regs[DATA_T : DATA_T + 2] = int(temperature * 100).to_bytes(2, "little")
        self.regs[STATUS] = P_DA | T_DA

    def scan(self):
        return [ADDR]

    def readfrom_mem(self, addr, reg, nbytes):
        assert addr == ADDR
        if reg == STATUS and self._polls_left is not None:
            self._polls_left -= 1
            if self._polls_left == 0:
                self._polls_left = None
                self.store(NEW)
        data = bytes(self.regs[reg : reg + nbytes])
        # Reading the last byte of an output clears its ready bit.
        if reg <= DATA_P + 2 < reg + nbytes:
            self.regs[STATUS] &= ~P_DA
        if reg <= DATA_T + 1 < reg + nbytes:
            self.regs[STATUS] &= ~T_DA
        return data

    def writeto_mem(self, addr, reg, buf):
        assert addr == ADDR
        value = buf[0]
        if reg == CTRL_2 and value & ONE_SHOT:
            assert self.regs[CTRL_1] & ODR_MASK == 0
            self._polls_left = self.conversion_polls
            value &= ~ONE_SHOT
        self.regs[reg] = value


@pytest.fixture
def drv():
    module, _ = load_driver_mock("wsen-pads", None, "wsen_pads")
    yield module
    cleanup_driver("wsen-pads", "wsen_pads")


READS = {
    "read_one_shot": lambda dev: dev.read_one_shot(),
    "read_one_shot_low_noise": lambda dev: dev.read_one_shot(low_noise=True),
    "read": lambda dev: dev.read(),
    "pressure_and_temperature": lambda dev: (dev.pressure_hpa(), dev.temperature()),
}


@pytest.mark.parametrize("read", READS.values(), ids=READS.keys())
@pytest.mark.parametrize("unread", [False, True], ids=["nothing_unread", "sample_unread"])
def test_mock_one_shot_returns_the_new_sample(drv, read, unread):
    chip = FakePADS()
    dev = drv.WSEN_PADS(chip)
    chip.store(OLD)
    if not unread:
        chip.regs[STATUS] = 0
    assert read(dev) == pytest.approx(NEW)


@pytest.mark.parametrize("read", READS.values(), ids=READS.keys())
def test_mock_one_shot_timeout_despite_an_unread_sample(drv, read):
    chip = FakePADS(conversion_polls=None)
    dev = drv.WSEN_PADS(chip)
    chip.store(OLD)
    with pytest.raises(drv.WSENPADSTimeout):
        read(dev)


def test_mock_read_one_shot_drops_the_last_continuous_sample(drv):
    chip = FakePADS()
    dev = drv.WSEN_PADS(chip)
    dev.set_continuous()
    chip.store(OLD)
    assert dev.read_one_shot() == pytest.approx(NEW)
    assert chip.regs[CTRL_1] & ODR_MASK == 0


def test_mock_trigger_one_shot_is_not_ready_before_the_conversion_ends(drv):
    chip = FakePADS()
    dev = drv.WSEN_PADS(chip)
    chip.store(OLD)
    dev.trigger_one_shot()
    assert [dev.data_ready() for _ in range(3)] == [False, False, True]
