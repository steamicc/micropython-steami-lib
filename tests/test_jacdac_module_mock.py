"""Mock tests of the Module and Service bases: binding, messages, devices()."""

import sys

import pytest

from tests.fake_machine.jacdac_line import (
    FakeClock,
    FakeJacdacDevice,
    FakeLine,
    cleanup_jacdac,
    load_jacdac,
)

LIGHT_LEVEL = 0x17DC9A1C
BUTTON = 0x1473A263
ROTARY = 0x10FA29C9


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def line(clock):
    return FakeLine(clock)


@pytest.fixture
def jd(clock, line):
    module = load_jacdac(clock=clock)
    module._bus = module.Bus(line.stm32_port())
    yield module
    cleanup_jacdac()


@pytest.fixture
def demo(jd):
    class DemoService(jd.Service):
        CLASS = LIGHT_LEVEL

    class DemoModule(jd.Module):
        _SERVICES = (DemoService,)
        _NAME = "Demo"
        configured = 0

        def _configure(self):
            type(self).configured += 1

        def level(self):
            return self._services[0].get(0x101) if self._bind() else None

    return DemoModule


def _device(id_hex, **kwargs):
    return FakeJacdacDevice(id_hex, [LIGHT_LEVEL], {0x101: b"\x00\x80"}, **kwargs)


def test_missing_module_prints_j01_once_mock(demo, clock, capsys):
    obj = demo()
    t0 = clock.ticks_ms()
    assert [obj.is_connected() for _ in range(3)] == [False, False, False]
    assert clock.ticks_ms() == t0
    assert capsys.readouterr().out == "[STeaMi] Demo: not on the Jacdac bus (J01)\n"


def test_unplugged_during_get_mock(demo, line, clock, capsys):
    fake = _device("aa00000000000001")
    line.plug(fake)
    obj = demo()
    assert obj.level() == b"\x00\x80"
    fake.silent = True
    line.unplug(fake)
    clock.advance(50_000)  # past the reply kept by get
    t0 = clock.ticks_ms()
    assert obj.level() is None
    assert clock.ticks_ms() - t0 <= 91
    t0 = clock.ticks_ms()
    assert obj.level() is None
    assert clock.ticks_ms() - t0 <= 31  # it already failed: one try, no retries
    clock.advance(2_001_000)
    t1 = clock.ticks_ms()
    assert obj.is_connected() is False
    assert obj.level() is None
    assert clock.ticks_ms() == t1
    assert capsys.readouterr().out.count("(J01)") == 1


def test_numbers_pick_devices_sorted_by_id_mock(demo, line):
    line.plug(_device("bb00000000000002"))
    line.plug(_device("aa00000000000001"))
    assert demo(1).device_id() == "bb00000000000002"
    assert demo(0).device_id() == "aa00000000000001"


def test_binding_is_durable_mock(demo, line, clock):
    aa, bb = _device("aa00000000000001"), _device("bb00000000000002")
    line.plug(aa)
    line.plug(bb)
    one = demo(1)
    assert one.device_id() == "bb00000000000002"
    line.unplug(aa)
    clock.advance(2_001_000)
    assert one.device_id() == "bb00000000000002"


def test_lost_object_takes_a_free_one_mock(demo, line, clock):
    aa, bb, cc = (_device(h) for h in ("aa00000000000001", "bb00000000000002", "cc00000000000003"))
    line.plug(aa)
    line.plug(bb)
    zero, one = demo(0), demo(1)
    assert (zero.device_id(), one.device_id()) == ("aa00000000000001", "bb00000000000002")
    line.unplug(aa)
    line.plug(cc)
    clock.advance(2_001_000)
    assert zero.device_id() == "cc00000000000003"
    line.plug(aa)
    clock.advance(10_000)
    assert zero.device_id() == "cc00000000000003"
    assert one.device_id() == "bb00000000000002"


def test_lost_object_takes_the_first_free_one_whatever_its_number_mock(demo, line, clock):
    # The number picks a module only for an object that never had one. Once lost, demo(1)
    # takes the first free module, not the second one of those on the bus.
    aa, bb, cc = (_device(h) for h in ("aa00000000000001", "bb00000000000002", "cc00000000000003"))
    line.plug(aa)
    line.plug(bb)
    one = demo(1)
    assert one.device_id() == "bb00000000000002"
    line.unplug(bb)
    line.plug(cc)
    clock.advance(2_001_000)
    assert one.device_id() == "aa00000000000001"  # of aa and cc, both free


def test_unplugged_module_is_kept_for_its_object_mock(demo, line, clock):
    # Issue #929: the object freed its holder when its module left.
    aa, bb = _device("aa00000000000001"), _device("bb00000000000002")
    line.plug(aa)
    line.plug(bb)
    zero, one = demo(0), demo(1)
    assert (zero.is_connected(), one.is_connected()) == (True, True)
    line.unplug(aa)
    line.unplug(bb)
    clock.advance(2_001_000)
    assert (zero.is_connected(), one.is_connected()) == (False, False)
    line.plug(bb)  # the second one comes back first: the first object leaves it alone
    assert zero.is_connected() is False
    assert one.device_id() == "bb00000000000002"
    line.plug(aa)
    assert (zero.device_id(), one.device_id()) == ("aa00000000000001", "bb00000000000002")


def test_replugged_module_wins_over_a_free_one_mock(demo, line, clock):
    aa, bb, cc = (_device(h) for h in ("aa00000000000001", "bb00000000000002", "cc00000000000003"))
    line.plug(bb)
    line.plug(cc)
    zero, one = demo(0), demo(1)
    assert (zero.device_id(), one.device_id()) == ("bb00000000000002", "cc00000000000003")
    line.unplug(bb)
    clock.advance(2_001_000)
    assert zero.is_connected() is False
    line.plug(aa)  # a free one, first by its id, arrives with the module coming back
    line.plug(bb)
    assert (zero.device_id(), one.device_id()) == ("bb00000000000002", "cc00000000000003")


def test_holders_do_not_pile_up_when_modules_change_mock(jd, demo, line, clock):
    devices = [_device("aa000000000000%02x" % k) for k in range(6)]
    zero = demo(0)
    line.plug(devices[0])
    assert zero.is_connected() is True
    for k in range(1, len(devices)):
        new = devices[k]
        line.unplug(devices[k - 1])
        clock.advance(2_001_000)
        assert zero.is_connected() is False
        line.plug(new)
        assert zero.device_id() == new.id.hex()
        assert len(jd._bus._holders) == 1  # the old holder is not left
    line.plug(devices[0])  # the first one is free again: an object of another number takes it
    assert demo(1).device_id() == devices[0].id.hex()


def test_a_module_that_changed_kind_is_left_mock(demo, line, capsys):
    # Issue #929: the object went back to its device by its id alone.
    aa, bb = _device("aa00000000000001"), _device("bb00000000000002")
    line.plug(aa)
    obj = demo()
    assert obj.device_id() == "aa00000000000001"
    capsys.readouterr()
    aa.services = (BUTTON,)  # the same id announces other services: not its kind any more
    line.announce_all()
    assert obj.is_connected() is False
    assert obj.level() is None
    assert capsys.readouterr().out == "[STeaMi] Demo: not on the Jacdac bus (J01)\n"
    line.plug(bb)
    assert obj.device_id() == "bb00000000000002"


def test_a_module_that_changed_kind_is_free_for_that_kind_mock(jd, demo, line):
    # Issue #879: held by its id alone, it was never given to an object of the new kind.
    aa = _device("aa00000000000001", restarts=5)
    line.plug(aa)
    old = demo()
    assert old.is_connected() is True
    aa.services, aa.restarts = (BUTTON,), 1  # flashed with another firmware
    line.announce_all()
    jd._bus.poll()
    key = jd.KeycapButton()
    assert jd._bus.ignored(key) == 1
    assert key.device_id() == "aa00000000000001"
    assert old.is_connected() is False
    assert jd._bus.ignored(key) == 0
    aa.services = (LIGHT_LEVEL,)  # its first firmware again: its first object finds it
    line.announce_all()
    assert (old.is_connected(), key.is_connected()) == (True, False)


def test_a_module_that_changed_kind_can_be_chosen_mock(jd, demo, line, clock):
    aa = _device("aa00000000000001", restarts=5)
    line.plug(aa)
    old = demo()
    assert old.is_connected() is True
    aa.services, aa.restarts = (BUTTON,), 1
    line.announce_all()
    tick = line.tick
    start = clock.ticks_ms()

    def ticked():
        if clock.ticks_ms() - start >= 500:
            line.tick = tick
            line.emit(aa, 1, 0x01)
        tick()

    line.tick = ticked
    chosen = jd.KeycapButton.choose("Press your button", timeout_ms=2000)
    assert chosen.device_id() == "aa00000000000001"


def test_a_number_past_the_modules_takes_nothing_mock(demo, line, capsys):
    # Issue #929: demo(2) with two modules took the first free one.
    line.plug(_device("aa00000000000001"))
    line.plug(_device("bb00000000000002"))
    two = demo(2)
    assert two.is_connected() is False  # two modules: there is no third one
    assert two.device_id() is None
    assert capsys.readouterr().out == "[STeaMi] Demo: not on the Jacdac bus (J01)\n"
    line.plug(_device("cc00000000000003"))
    assert two.device_id() == "cc00000000000003"


def test_the_number_of_a_held_module_takes_the_first_free_one_mock(jd, demo, line):
    class Other(demo):  # another kind of object, as one bound by choose()
        pass

    line.plug(_device("aa00000000000001"))
    line.plug(_device("bb00000000000002"))
    assert Other(0).device_id() == "aa00000000000001"
    assert demo(0).device_id() == "bb00000000000002"


def test_same_number_same_device_mock(demo, line):
    line.plug(_device("aa00000000000001"))
    line.plug(_device("bb00000000000002"))
    assert demo(1).device_id() == demo(1).device_id() == "bb00000000000002"


def test_a_shared_module_stays_held_while_an_object_is_left_mock(jd, demo, line, clock):
    # Issue #929: the first object that saw the module gone freed it for both.
    aa, bb = _device("aa00000000000001"), _device("bb00000000000002")
    line.plug(aa)
    line.plug(bb)
    first, second, lost = demo(0), demo(0), demo(1)
    assert [obj.device_id() for obj in (first, second, lost)] == [aa.id.hex()] * 2 + [bb.id.hex()]
    line.unplug(aa)
    line.unplug(bb)
    clock.advance(2_001_000)
    assert (first.is_connected(), lost.is_connected()) == (False, False)
    line.plug(aa)  # back before the second object looked: it is still on it
    assert lost.device_id() is None  # a lost object takes a free module, and this one is not
    assert (second.device_id(), first.device_id()) == (aa.id.hex(), aa.id.hex())
    line.unplug(aa)
    clock.advance(2_001_000)
    assert (first.is_connected(), second.is_connected()) == (False, False)
    assert sorted(jd._bus._holders.values()) == [aa.id, bb.id]  # unplugged: kept all the same
    line.plug(aa)
    assert lost.device_id() is None  # even once every object of the number saw it gone
    assert (first.device_id(), second.device_id()) == (aa.id.hex(), aa.id.hex())


def test_objects_of_one_number_move_together_mock(jd, demo, line, clock):
    aa, bb, cc = (_device(h) for h in ("aa00000000000001", "bb00000000000002", "cc00000000000003"))
    line.plug(aa)
    line.plug(bb)
    first, second, lost = demo(0), demo(0), demo(1)
    assert [obj.device_id() for obj in (first, second, lost)] == [aa.id.hex()] * 2 + [bb.id.hex()]
    line.unplug(aa)
    line.unplug(bb)
    line.plug(cc)
    clock.advance(2_001_000)
    assert first.device_id() == cc.id.hex()  # it moved: the second one did not look yet
    line.plug(aa)
    assert second.device_id() == cc.id.hex()  # it follows, even with its old module back
    assert sorted(jd._bus._holders.values()) == [bb.id, cc.id]
    assert lost.device_id() == aa.id.hex()  # left by both: free for a lost object
    assert (first.device_id(), second.device_id()) == (cc.id.hex(), cc.id.hex())


def test_j02_when_a_module_of_the_kind_is_ignored_mock(demo, line, capsys):
    line.plug(_device("aa00000000000001"))
    line.plug(_device("bb00000000000002"))
    demo().is_connected()
    out = capsys.readouterr().out
    assert out.count("(J02)") == 1
    assert "aa000000" in out
    assert "DemoModule(1)" in out


def test_no_j02_when_every_module_is_used_mock(demo, line, capsys):
    line.plug(_device("aa00000000000001"))
    line.plug(_device("bb00000000000002"))
    zero, one = demo(0), demo(1)
    zero.is_connected()
    one.is_connected()
    assert capsys.readouterr().out.count("(J02)") == 1  # only when zero bound alone


def test_restart_reconfigures_mock(demo, line):
    fake = _device("aa00000000000001", restarts=3)
    line.plug(fake)
    obj = demo()
    obj.is_connected()
    fake.restarts = 1
    line.announce_all()
    obj.is_connected()
    assert demo.configured == 2


def test_replugged_module_is_reconfigured_mock(demo, line, clock):
    fake = _device("aa00000000000001")
    line.plug(fake)
    obj = demo()
    obj.is_connected()
    line.unplug(fake)
    clock.advance(2_001_000)
    assert obj.is_connected() is False
    line.plug(fake)
    assert obj.is_connected() is True
    assert demo.configured == 2


def test_exclusion_mock(jd, line):
    class ButtonService(jd.Service):
        CLASS = BUTTON

    class Keycap(jd.Module):
        _SERVICES = (ButtonService,)
        _EXCLUDES = (ROTARY,)
        _NAME = "Keycap"

    line.plug(FakeJacdacDevice("f09666b4eb3f157c", [ROTARY, BUTTON]))
    assert Keycap().is_connected() is False
    line.plug(FakeJacdacDevice("5bed83affb0c5dae", [BUTTON]))
    assert Keycap().device_id() == "5bed83affb0c5dae"


def test_identify_sends_the_control_command_mock(demo, line):
    fake = _device("aa00000000000001")
    line.plug(fake)
    demo().identify()
    assert fake.commands == [(0, 0x81, b"")]


def test_devices_names_mock(jd, line, capsys):
    line.plug(FakeJacdacDevice("e031165675cb77ef", [LIGHT_LEVEL], product=973683863))
    line.plug(FakeJacdacDevice("f09666b4eb3f157c", [ROTARY, BUTTON]))
    listing = jd.devices()
    assert listing[0] == ("e031165675cb77ef", "Light Sensor")
    assert listing[1][0] == "f09666b4eb3f157c"
    assert "10fa29c9" in listing[1][1]
    assert "e031165675cb77ef Light Sensor" in capsys.readouterr().out


def test_devices_retries_a_missing_product_id_mock(jd, line):
    rotary = FakeJacdacDevice("f09666b4eb3f157c", [ROTARY, BUTTON])
    line.plug(rotary)
    jd.devices()
    rotary.registers[(0, 0x181)] = (984959466).to_bytes(4, "little")
    assert jd.devices() == [("f09666b4eb3f157c", "Rotary Button")]


def test_has_nan_mock(jd):
    nan = float("nan")
    assert jd.has_nan(1, (0, 0, nan)) is True
    assert jd.has_nan(nan) is True
    assert jd.has_nan(1, 2.5, (0, 0, 255)) is False


def test_devices_is_loaded_on_first_use_mock(jd, line):
    assert "jacdac_devices" not in sys.modules
    line.plug(FakeJacdacDevice("e031165675cb77ef", [LIGHT_LEVEL], product=973683863))
    assert jd.devices() == [("e031165675cb77ef", "Light Sensor")]
    assert "jacdac_devices" in sys.modules


def test_unknown_attribute_raises_mock(jd):
    # The name alone: the online editor reads it to suggest the right spelling.
    with pytest.raises(AttributeError, match=r"^NoSuchModule$"):
        jd.NoSuchModule  # noqa: B018
    assert "jacdac_lightsensor" not in sys.modules


def test_a_file_missing_behind_a_module_is_named_mock(jd, monkeypatch):
    monkeypatch.setitem(sys.modules, "jacdac_sensor", None)  # not on the board
    with pytest.raises(ImportError, match="jacdac_sensor"):
        jd.EnvSensor  # noqa: B018


@pytest.mark.parametrize("name", ["sensor", "byteport", "slider", "SLIDER"])
def test_a_file_without_that_class_is_an_attribute_error_mock(jd, name):
    with pytest.raises(AttributeError, match=name):
        getattr(jd, name)


# -- a silent chain (issue #1036): a Power module without its charger switches off all the others

CHARGER = (
    "[STeaMi] Demo: not on the Jacdac bus, nor any module: "
    "check the charger of the Power module (J01)\n"
)


@pytest.fixture
def hungry(demo):
    demo._HUNGRY = True
    return demo


def test_silent_chain_names_the_charger_mock(hungry, capsys):
    obj = hungry()
    assert [obj.is_connected() for _ in range(3)] == [False, False, False]
    assert capsys.readouterr().out == CHARGER


def test_chain_that_goes_off_names_the_charger_mock(hungry, line, clock, capsys):
    # The modules go off together, but their last announces are up to 500 ms apart.
    mine, other = _device("aa00000000000001"), FakeJacdacDevice("bb00000000000002", [BUTTON])
    line.plug(mine)
    obj = hungry()
    assert obj.is_connected() is True
    line.unplug(mine)
    clock.advance(400_000)
    line.plug(other)  # the last announce of the other one
    assert obj.is_connected() is True
    line.unplug(other)
    capsys.readouterr()
    clock.advance(1_700_000)
    assert obj.is_connected() is False
    assert capsys.readouterr().out == CHARGER


def test_other_modules_heard_no_charger_mock(hungry, line, capsys):
    line.plug(FakeJacdacDevice("bb00000000000002", [BUTTON]))
    assert hungry().is_connected() is False
    assert capsys.readouterr().out == "[STeaMi] Demo: not on the Jacdac bus (J01)\n"


@pytest.mark.parametrize("name", ["PowerModule", "Relay", "RgbStrip", "Servo"])
def test_modules_of_a_chain_with_a_power_module_mock(jd, name, capsys):
    assert getattr(jd, name)().is_connected() is False
    assert "check the charger of the Power module (J01)" in capsys.readouterr().out
