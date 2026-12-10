"""A disassembler for listings: many instructions at once, labels, and where code goes.

cpu8080.opcodes.disassemble() decodes one instruction. This builds on it for tools that
show code, like the debugger in the browser demo:

    lines(read, start, count)      count instructions from `start`
    around(read, pc, before, after)  a window of code with `pc` in it: the instructions
                                   just before pc, pc's own, and the ones after it
    code_labels(program)           address -> label, from an assembled program, to put the
                                   names (PUTS, GETCHAR...) back into a listing

The 8080's instructions are 1 to 3 bytes long, so going backwards from an address is a
guess: the same bytes can be read as different instructions depending on where you start.
around() tries every start up to 3 bytes per instruction back and keeps the one farthest
back whose instructions land exactly on pc: wrong guesses tend to fall back into step
with the real instructions within a few bytes, so the longest reach is the safest bet.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .opcodes import OPCODES, disassemble, hex_literal

if TYPE_CHECKING:
    from asm8080 import Program

Read = Callable[[int], int]


@dataclass(frozen=True, slots=True)
class Line:
    address: int
    data: bytes          # the instruction's bytes (1-3)
    text: str            # e.g. "CALL 0043H", or "CALL PUTS" with labels
    label: str | None    # the label at this address, if known
    target: int | None   # where a JMP/CALL/Jcc/Ccc/RST goes (None for other instructions)

    @property
    def size(self) -> int:
        return len(self.data)

    @property
    def hex(self) -> str:
        return " ".join(f"{b:02X}" for b in self.data)

    def as_dict(self) -> dict:
        return {"address": self.address, "bytes": self.hex, "text": self.text,
                "label": self.label, "target": self.target, "size": self.size}


def target(read: Read, address: int) -> int | None:
    """Where the jump, call or RST at `address` goes (None: not one, or PCHL/RET)."""
    op = OPCODES[read(address & 0xFFFF)]
    if op.name == "RST":
        return op.code & 0x38
    if op.operand == "a16" and op.name[0] in "JC":  # JMP, Jcc, CALL, Ccc
        return read((address + 1) & 0xFFFF) | (read((address + 2) & 0xFFFF) << 8)
    return None


def is_call(read: Read, address: int) -> bool:
    """A CALL, conditional call or RST: what a debugger's "step over" steps over."""
    op = OPCODES[read(address & 0xFFFF)]
    return op.name == "RST" or (op.name[0] == "C" and op.operand == "a16")


RETURNS = frozenset(("RET", "RNZ", "RZ", "RNC", "RC", "RPO", "RPE", "RP", "RM"))


def is_return(read: Read, address: int) -> bool:
    """A RET or conditional return (whether or not the condition will be true)."""
    return OPCODES[read(address & 0xFFFF)].name in RETURNS


def size(read: Read, address: int) -> int:
    return OPCODES[read(address & 0xFFFF)].size


def line(read: Read, address: int, labels: Mapping[int, str] | None = None) -> Line:
    """The instruction at `address`. With labels, an address operand (of a jump, a call,
    LDA, STA, LHLD or SHLD) is shown as the label at that address: CALL PUTS, LHLD COUNT.
    (Not LXI, whose 16 bits are as likely to be a number, and not RST.)"""
    address &= 0xFFFF
    text, length = disassemble(read, address)
    data = bytes(read((address + i) & 0xFFFF) for i in range(length))
    op = OPCODES[data[0]]
    if labels and op.operand == "a16":
        where = data[1] | data[2] << 8
        if where in labels:
            text = text.replace(hex_literal(where, 4), labels[where])
    return Line(address, data, text, labels.get(address) if labels else None, target(read, address))


def lines(read: Read, start: int, count: int, labels: Mapping[int, str] | None = None) -> list[Line]:
    """`count` instructions, one after the other, from `start` (wrapping at FFFFH)."""
    out, address = [], start & 0xFFFF
    for _ in range(count):
        out.append(line(read, address, labels))
        address = (address + out[-1].size) & 0xFFFF
    return out


def _lands_on(read: Read, start: int, pc: int) -> list[int] | None:
    """The instruction addresses from start up to pc, if decoding from start hits pc exactly."""
    addresses, address = [], start
    while address < pc:
        addresses.append(address)
        address += size(read, address)
    return addresses if address == pc else None


def around(read: Read, pc: int, before: int = 6, after: int = 12,
           labels: Mapping[int, str] | None = None) -> list[Line]:
    """About `before` instructions before pc, the one at pc, and `after` more.

    Fewer come before pc near 0000H (it does not wrap backwards) or when no start
    decodes cleanly into pc. A label is a sure start of an instruction, so when labels
    are given, only runs that pass through the nearest label before pc are kept.
    """
    pc &= 0xFFFF
    reach = min(3 * before + 3, pc)
    runs = [run for back in range(reach, 0, -1)
            if (run := _lands_on(read, pc - back, pc)) is not None]
    label = max((a for a in (labels or {}) if pc - reach <= a < pc), default=None)
    if label is not None and any(label in run for run in runs):
        runs = [run for run in runs if label in run]
    earlier = runs[0] if runs else []  # the start farthest back that decodes into pc
    earlier = earlier[-before:] if before else []
    return [line(read, a, labels) for a in earlier] + lines(read, pc, 1 + after, labels)


def code_labels(program: "Program") -> dict[int, str]:
    """address -> label, for the labels on code and data lines (not EQU or SET names).
    When two labels share an address, the first one in the source wins."""
    from asm8080.symbols import label_addresses
    return label_addresses(program)
