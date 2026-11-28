"""Check that the microphone's DMA interrupt path runs from RAM.

The IMP34DT05 module of lib/im34dt05/cmod keeps capturing while the flash
is erased or programmed only if nothing its DMA interrupt runs is read from
flash. The firmware's linker script copies DMA2_Channel1_IRQHandler,
HAL_DMA_IRQHandler and every im34dt05_isr_* function into RAM; this script
checks the linked firmware.elf:

- each of those symbols lies in RAM (SRAM1, 0x20000000-0x2002FFFF);
- their code names no flash address (0x08000000-0x080FFFFF): no branch or
  call into flash (a call to memcpy, memset or a libgcc __aeabi_* helper,
  a cold part split into .text.unlikely), no literal-pool word and no
  movw/movt pair holding a flash address (a const table or a float
  constant left in .rodata).

A linked ELF has no relocations: the addresses are read from the
disassembly. When no im34dt05_isr_* symbol exists (a firmware built without
the microphone module), there is nothing to check and the script passes.

Usage: python3 scripts/check_isr_in_ram.py <firmware.elf>
Exits 0 when the path is in RAM, 1 when it is not, 2 on a usage error.
"""

import re
import subprocess
import sys

RAM_START = 0x20000000
RAM_END = 0x20030000  # SRAM1, 192 KB
FLASH_START = 0x08000000
FLASH_END = 0x08100000  # the whole 1 MB flash

HANDLERS = ("DMA2_Channel1_IRQHandler", "HAL_DMA_IRQHandler")
ISR_PREFIX = "im34dt05_isr_"

NM = "arm-none-eabi-nm"
OBJDUMP = "arm-none-eabi-objdump"

# Every branch: b, bl, blx and the conditional b<cc>, with an optional
# width suffix (b.w, bne.w, beq.n). Narrower than ^b[a-z]* so that bic,
# bfi or bkpt are not read as branches.
BRANCH = re.compile(
    r"^(b|bl|blx|b(eq|ne|cs|hs|cc|lo|mi|pl|vs|vc|hi|ls|ge|lt|gt|le|al))(\.w|\.n)?$"
)
COMPARE_BRANCH = re.compile(r"^cbn?z(\.n)?$")

# An instruction line of objdump -d: "addr:<TAB>bytes<TAB>mnemonic<TAB>operands".
INSTRUCTION = re.compile(r"^\s*[0-9a-f]+:\t[0-9a-f ]+\t(\S+)\s*(.*)$")
# A function header: "2000042c <DMA2_Channel1_IRQHandler>:".
HEADER = re.compile(r"^([0-9a-f]+) <(.+)>:$")
HEX_TARGET = re.compile(r"^(0x)?[0-9a-f]+$")
IMMEDIATE = re.compile(r"#(0x[0-9a-f]+|\d+)")


def in_ram(address):
    return RAM_START <= address < RAM_END


def in_flash(address):
    return FLASH_START <= address < FLASH_END


def parse_nm(text):
    """Map each defined symbol of `nm -S` output to (address, size)."""
    symbols = {}
    for line in text.splitlines():
        fields = line.split()
        if len(fields) == 4:
            address, size, _kind, name = fields
        elif len(fields) == 3:
            address, _kind, name = fields
            size = "0"
        else:
            continue  # undefined symbol ("U name") or blank line
        try:
            symbols.setdefault(name, (int(address, 16), int(size, 16)))
        except ValueError:
            continue
    return symbols


def function_bodies(objdump_text, names):
    """Instruction lines of each function of `names` in `objdump -d` output."""
    wanted = set(names)
    bodies = {}
    current = None
    for line in objdump_text.splitlines():
        header = HEADER.match(line)
        if header:
            current = header.group(2) if header.group(2) in wanted else None
            if current is not None:
                bodies.setdefault(current, [])
            continue
        if current is None:
            continue
        if INSTRUCTION.match(line):
            bodies[current].append(line)
        elif not line.strip() or line.startswith("Disassembly of section"):
            current = None
    return bodies


def _branch_targets(operands):
    """Hex addresses among the operands of a branch (registers are skipped)."""
    tokens = re.split(r"[,\s]+", operands.split("<")[0])
    return [int(token, 16) for token in tokens if HEX_TARGET.match(token)]


def flash_refs(lines):
    """Describe each flash address that the instruction `lines` use."""
    refs = []
    low_half = {}  # register -> low 16 bits loaded by its last movw
    for line in lines:
        match = INSTRUCTION.match(line)
        if not match:
            continue
        mnemonic = match.group(1)
        operands = match.group(2).split("@")[0].strip()
        where = line.strip()
        if BRANCH.match(mnemonic) or COMPARE_BRANCH.match(mnemonic):
            refs.extend(
                "branch into flash (0x{:08x}): {}".format(t, where)
                for t in _branch_targets(operands)
                if in_flash(t)
            )
        elif mnemonic == ".word":
            value = int(operands, 16) if HEX_TARGET.match(operands) else None
            if value is not None and in_flash(value):
                refs.append(
                    "literal word holding a flash address (0x{:08x}): {}".format(value, where)
                )
        elif mnemonic in {"movw", "movt"}:
            register = operands.split(",")[0].strip()
            immediate = IMMEDIATE.search(operands)
            if immediate is None:
                continue
            value = int(immediate.group(1), 0)
            if mnemonic == "movw":
                low_half[register] = value
            elif register in low_half:
                address = (value << 16) | low_half.pop(register)
                if in_flash(address):
                    refs.append(
                        "movw/movt of a flash address (0x{:08x}): {}".format(address, where)
                    )
    return refs


def read_tool(args):
    """Run a binutils tool and return what it prints."""
    return subprocess.run(args, capture_output=True, text=True, check=True).stdout


def main(argv):
    if len(argv) != 2:
        print("usage: python3 scripts/check_isr_in_ram.py <firmware.elf>", file=sys.stderr)
        return 2
    elf = argv[1]
    symbols = parse_nm(read_tool([NM, "-S", elf]))
    isr_names = sorted(name for name in symbols if name.startswith(ISR_PREFIX))
    if not isr_names:
        print("microphone module not linked: no {}* symbol, nothing to check.".format(ISR_PREFIX))
        return 0

    problems = []
    names = []
    for name in (*HANDLERS, *isr_names):
        if name not in symbols:
            problems.append("{}: not found in the firmware".format(name))
            continue
        names.append(name)
        address, size = symbols[name]
        last = address + max(size, 1) - 1
        if not (in_ram(address) and in_ram(last)):
            problems.append("{}: at 0x{:08x}, not in RAM".format(name, address))

    bodies = function_bodies(read_tool([OBJDUMP, "-d", elf]), names)
    for name in names:
        problems.extend("{}: {}".format(name, ref) for ref in flash_refs(bodies.get(name, [])))

    if problems:
        print("The microphone IRQ path reads the flash:")
        for problem in problems:
            print("  " + problem)
        return 1
    print("The microphone IRQ path runs from RAM:")
    for name in names:
        address, size = symbols[name]
        print("  0x{:08x} {:5d} B  {}".format(address, size, name))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
