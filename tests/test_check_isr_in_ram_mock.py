"""Tests for scripts/check_isr_in_ram.py, over canned nm and objdump text."""

import importlib.util
from pathlib import Path

REPO = Path(__file__).parent.parent
SCRIPT = REPO / "scripts" / "check_isr_in_ram.py"

_spec = importlib.util.spec_from_file_location("check_isr_in_ram", SCRIPT)
check = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check)

# Symbols of a firmware where the whole IRQ path is in RAM (nm -S).
NM_OK = """\
08000000 00000188 T isr_vector_flash
08001000 00000040 T main
08004000 00000020 T memcpy
2000042c 00000010 T DMA2_Channel1_IRQHandler
2000043c 00000094 T HAL_DMA_IRQHandler
200004d0 00000030 T im34dt05_isr_dma_half
20000500 00000040 T im34dt05_isr_half
20000540 00000020 t im34dt05_isr_ring_push
20001234 00000004 B dma_handle
         U undefined_symbol
"""

# Their disassembly (objdump -d): internal branches, a call by pointer
# (bx r3), a branch to another RAM function and a literal pool in RAM.
OBJDUMP_HEAD = """\

firmware.elf:     file format elf32-littlearm


Disassembly of section .isr_vector:

2000042c <DMA2_Channel1_IRQHandler>:
2000042c:\t4b01      \tldr\tr3, [pc, #4]\t@ (20000434 <DMA2_Channel1_IRQHandler+0x8>)
2000042e:\t6998      \tldr\tr0, [r3, #24]
20000430:\tb108      \tcbz\tr0, 20000436 <DMA2_Channel1_IRQHandler+0xa>
20000432:\tf000 b803 \tb.w\t2000043c <HAL_DMA_IRQHandler>
20000436:\t4770      \tbx\tlr
20000438:\t20001234 \t.word\t0x20001234

2000043c <HAL_DMA_IRQHandler>:
2000043c:\t6c03      \tldr\tr3, [r0, #64]\t@ 0x40
2000043e:\td001      \tbeq.n\t20000444 <HAL_DMA_IRQHandler+0x8>
20000440:\t6ac3      \tldr\tr3, [r0, #44]\t@ 0x2c
20000442:\t4718      \tbx\tr3
20000444:\t4770      \tbx\tlr

200004d0 <im34dt05_isr_dma_half>:
200004d0:\tb510      \tpush\t{r4, lr}
200004d2:\tf000 f815 \tbl\t20000500 <im34dt05_isr_half>
200004d6:\tbd10      \tpop\t{r4, pc}

20000540 <im34dt05_isr_ring_push>:
20000540:\t4770      \tbx\tlr

"""

HALF_OK = [
    "20000500:\tb508      \tpush\t{r3, lr}",
    "20000502:\tf7ff ff1d \tbl\t20000540 <im34dt05_isr_ring_push>",
    "20000506:\tf020 0003 \tbic.w\tr0, r0, #3",
    "2000050a:\tf240 4334 \tmovw\tr3, #1076\t@ 0x434",
    "2000050e:\tf2c2 0300 \tmovt\tr3, #8192\t@ 0x2000",
    "20000512:\tbd08      \tpop\t{r3, pc}",
]

OBJDUMP_TAIL = """\

Disassembly of section .text:

08001000 <main>:
08001000:\tf003 f800 \tbl\t08004000 <memcpy>
08001004:\t4770      \tbx\tlr
"""


def _objdump(half_lines):
    """objdump text whose im34dt05_isr_half body is `half_lines`."""
    body = "20000500 <im34dt05_isr_half>:\n" + "\n".join(half_lines) + "\n"
    return OBJDUMP_HEAD + body + OBJDUMP_TAIL


def _with(*extra):
    """A body of im34dt05_isr_half with `extra` lines before its return."""
    return HALF_OK[:-1] + list(extra) + HALF_OK[-1:]


def _run(monkeypatch, nm_text, objdump_text):
    """Run main() on a fake ELF whose tools print the given text."""

    def fake_tool(args):
        if args[0].endswith("nm"):
            return nm_text
        assert args[0].endswith("objdump")
        return objdump_text

    monkeypatch.setattr(check, "read_tool", fake_tool)
    return check.main(["check_isr_in_ram.py", "firmware.elf"])


# --- Pure helpers -------------------------------------------------------------


def test_mock_parse_nm_reads_address_and_size():
    symbols = check.parse_nm(NM_OK)
    assert symbols["HAL_DMA_IRQHandler"] == (0x2000043C, 0x94)
    assert symbols["im34dt05_isr_ring_push"] == (0x20000540, 0x20)
    assert "undefined_symbol" not in symbols


def test_mock_parse_nm_accepts_a_symbol_without_size():
    assert check.parse_nm("20000000 T _ram_start\n") == {"_ram_start": (0x20000000, 0)}


def test_mock_function_bodies_split_the_disassembly():
    bodies = check.function_bodies(
        _objdump(HALF_OK), ["DMA2_Channel1_IRQHandler", "im34dt05_isr_half", "absent"]
    )
    assert sorted(bodies) == ["DMA2_Channel1_IRQHandler", "im34dt05_isr_half"]
    assert len(bodies["DMA2_Channel1_IRQHandler"]) == 6
    assert bodies["im34dt05_isr_half"][1].endswith("<im34dt05_isr_ring_push>")


def test_mock_flash_refs_of_a_clean_body_is_empty():
    assert check.flash_refs(HALF_OK) == []


# --- main() -------------------------------------------------------------------


def test_mock_not_linked_passes(monkeypatch, capsys):
    nm_text = "08001000 00000040 T main\n2000043c 00000094 T HAL_DMA_IRQHandler\n"
    assert _run(monkeypatch, nm_text, OBJDUMP_TAIL) == 0
    assert "microphone module not linked" in capsys.readouterr().out


def test_mock_all_in_ram_passes(monkeypatch, capsys):
    assert _run(monkeypatch, NM_OK, _objdump(HALF_OK)) == 0
    out = capsys.readouterr().out
    for name in ("DMA2_Channel1_IRQHandler", "HAL_DMA_IRQHandler", "im34dt05_isr_half"):
        assert name in out


def test_mock_symbol_in_flash_fails(monkeypatch, capsys):
    nm_text = NM_OK + "08012000 00000010 t im34dt05_isr_level_add\n"
    assert _run(monkeypatch, nm_text, _objdump(HALF_OK)) == 1
    assert "im34dt05_isr_level_add" in capsys.readouterr().out


def test_mock_cold_part_in_flash_fails(monkeypatch, capsys):
    # gcc may split the cold part of an O2 function into .text.unlikely.*,
    # which the *(.text.im34dt05_isr_*) line of the linker script misses.
    nm_text = NM_OK + "08012000 00000010 t im34dt05_isr_half.cold\n"
    assert _run(monkeypatch, nm_text, _objdump(HALF_OK)) == 1
    assert "im34dt05_isr_half.cold" in capsys.readouterr().out


def test_mock_branch_to_flash_fails(monkeypatch, capsys):
    half = _with("20000510:\tf7ff ff1d \tbl\t0x08012345")
    assert _run(monkeypatch, NM_OK, _objdump(half)) == 1
    out = capsys.readouterr().out
    assert "im34dt05_isr_half" in out
    assert "0x08012345" in out


def test_mock_branch_to_flash_without_0x_fails(monkeypatch):
    # objdump prints branch targets in hex without the 0x prefix.
    half = _with("20000510:\tf7ff ff1d \tbl\t8012344 <memset>")
    assert _run(monkeypatch, NM_OK, _objdump(half)) == 1


def test_mock_tail_call_to_flash_fails(monkeypatch):
    half = _with("20000510:\tf011 bf00 \tb.w\t0x08012345")
    assert _run(monkeypatch, NM_OK, _objdump(half)) == 1


def test_mock_conditional_tail_call_to_flash_fails(monkeypatch):
    half = _with("20000510:\tf411 8f00 \tbne.w\t0x08012345")
    assert _run(monkeypatch, NM_OK, _objdump(half)) == 1


def test_mock_cbz_to_flash_fails(monkeypatch):
    half = _with("20000510:\tb108      \tcbz\tr0, 0x08012345")
    assert _run(monkeypatch, NM_OK, _objdump(half)) == 1


def test_mock_movw_movt_flash_address_fails(monkeypatch):
    half = _with(
        "20000510:\tf242 3345 \tmovw\tr3, #0x2345",
        "20000514:\tf6c0 0301 \tmovt\tr3, #0x0801",
    )
    assert _run(monkeypatch, NM_OK, _objdump(half)) == 1


def test_mock_movw_movt_decimal_flash_address_fails(monkeypatch):
    # objdump prints the immediates in decimal, with the hex in a comment.
    half = _with(
        "20000510:\tf242 3345 \tmovw\tr3, #9029\t@ 0x2345",
        "20000514:\tf6c0 0301 \tmovt\tr3, #2049\t@ 0x801",
    )
    assert _run(monkeypatch, NM_OK, _objdump(half)) == 1


def test_mock_movt_on_another_register_passes(monkeypatch):
    half = _with(
        "20000510:\tf242 3345 \tmovw\tr3, #0x2345",
        "20000514:\tf6c0 0201 \tmovt\tr2, #0x0801",
    )
    assert _run(monkeypatch, NM_OK, _objdump(half)) == 0


def test_mock_bic_is_not_a_branch(monkeypatch):
    half = _with(
        "20000510:\tf020 0003 \tbic\tr0, r0, #3",
        "20000514:\tf36f 0001 \tbfi\tr0, r1, #0, #2",
        "20000518:\tbe00      \tbkpt\t0x0000",
    )
    assert _run(monkeypatch, NM_OK, _objdump(half)) == 0


def test_mock_literal_to_flash_fails(monkeypatch, capsys):
    half = _with("20000510:\t0801abcd \t.word\t0x0801abcd")
    assert _run(monkeypatch, NM_OK, _objdump(half)) == 1
    assert "0x0801abcd" in capsys.readouterr().out


def test_mock_literal_in_ram_passes(monkeypatch):
    half = _with("20000510:\t20001234 \t.word\t0x20001234")
    assert _run(monkeypatch, NM_OK, _objdump(half)) == 0


def test_mock_missing_handler_fails(monkeypatch, capsys):
    nm_text = NM_OK.replace(
        "2000043c 00000094 T HAL_DMA_IRQHandler", "08003000 00000094 T HAL_DMA_IRQHandler"
    )
    assert _run(monkeypatch, nm_text, _objdump(HALF_OK)) == 1
    assert "HAL_DMA_IRQHandler" in capsys.readouterr().out


def test_mock_absent_handler_fails(monkeypatch, capsys):
    nm_text = NM_OK.replace("2000042c 00000010 T DMA2_Channel1_IRQHandler\n", "")
    assert _run(monkeypatch, nm_text, _objdump(HALF_OK)) == 1
    assert "DMA2_Channel1_IRQHandler" in capsys.readouterr().out


def test_mock_main_needs_one_argument(capsys):
    assert check.main(["check_isr_in_ram.py"]) == 2
    assert "usage" in capsys.readouterr().err.lower()
