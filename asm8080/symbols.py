"""Symbol files: where the labels of an assembled program are.

    python -m asm8080 prog.asm -s prog.sym

writes one line per label, `ADDRESS NAME` with the address in hex, in address order:

    2100 START
    2113 LOOP
    2140 TEXT

A debugger reads this to show `JNZ LOOP` instead of `JNZ 2113H`. Only labels count, not
names given a value with EQU or SET (those are constants, not places in memory).
"""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .assembler import Program


def label_addresses(program: "Program") -> dict[int, str]:
    """address -> label, for the labels on code and data lines. When two labels share an
    address, the first one in the source wins."""
    found: dict[int, str] = {}
    for entry in program.listing:
        label, op = entry.line.label, entry.line.op
        if label and op not in ("EQU", "SET") and entry.address is not None:
            found.setdefault(entry.address, label)
    return found


def format_symbols(program: "Program") -> str:
    """The symbol file for a program (see the module's docstring)."""
    return "".join(f"{address:04X} {name}\n" for address, name in sorted(label_addresses(program).items()))


def parse_symbols(text: str) -> dict[int, str]:
    """Read a symbol file back: address -> label. Blank lines and ; comments are skipped."""
    found: dict[int, str] = {}
    for number, line in enumerate(text.splitlines(), start=1):
        line = line.split(";", 1)[0].strip()
        if not line:
            continue
        try:
            address, name = line.split()
            found[int(address, 16)] = name
        except ValueError:
            raise ValueError(f"symbol file line {number}: expected 'ADDRESS NAME', got {line!r}") from None
    return found
