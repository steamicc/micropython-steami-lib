"""The settings of the board under test (tests/runner/jacdac_board.py)."""

import pytest

from tests.runner import mpremote_bridge
from tests.runner.jacdac_board import JACDAC, JacdacBoard


class FakeBridge:
    def __init__(self, result=None):
        self.calls = []
        self._result = result

    def run_raw_script(self, script, mount_dir=None, timeout=30):
        self.calls.append((script, mount_dir, timeout))
        return self._result

    def run_raw_script_streaming(self, script, on_line, mount_dir=None, timeout=60):
        self.calls.append((script, mount_dir, timeout))
        on_line("SYNC x")
        return self._result


def test_the_sources_are_mounted_by_default_mock():
    bridge = FakeBridge(4)
    board = JacdacBoard(bridge)
    assert board.run("result = 4\n") == 4
    lines = []
    assert board.stream("result = 4\n", lines.append) == 4
    assert lines == ["SYNC x"]
    assert bridge.calls == [("result = 4\n", JACDAC, 30), ("result = 4\n", JACDAC, 60)]


def test_an_installed_library_is_not_mounted_and_the_delay_can_grow_mock():
    bridge = FakeBridge()
    board = JacdacBoard(bridge, installed=True, timeout=150)
    board.run("a")
    board.stream("b", print)
    assert bridge.calls == [("a", None, 150), ("b", None, 150)]


def test_the_port_of_the_board_is_asked_once_mock():
    bridge = FakeBridge("jacdac_port_rp2")
    board = JacdacBoard(bridge)
    assert board.port_name() == board.port_name() == "jacdac_port_rp2"
    assert len(bridge.calls) == 1


def test_a_test_of_the_stm32_port_is_skipped_on_another_one_mock():
    JacdacBoard(FakeBridge("jacdac_port_stm32wb")).need_stm32_port()
    with pytest.raises(pytest.skip.Exception, match="jacdac_port_rp2"):
        JacdacBoard(FakeBridge("jacdac_port_rp2")).need_stm32_port()


def test_the_bridge_hands_the_delay_to_mpremote_mock(monkeypatch):
    seen = []

    def fake_run(cmd, timeout, **_):
        seen.append(timeout)
        return mpremote_bridge.subprocess.CompletedProcess(cmd, 0, stdout="1\n", stderr="")

    monkeypatch.setattr(mpremote_bridge.subprocess, "run", fake_run)
    bridge = mpremote_bridge.MpremoteBridge(port="/dev/null")
    assert bridge.run_raw_script("result = 1\n") == 1
    assert bridge.run_raw_script("result = 1\n", timeout=90) == 1
    assert seen == [30, 90]
