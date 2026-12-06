"""A two-pass Intel 8080 assembler.

Source format (classic Intel / CP/M ASM):

    LABEL:  MNEMONIC  operands   ; comment
    LABEL   MNEMONIC  operands   ; a name in column 1 is a label, the colon is optional
    NAME    EQU       expression

Directives:
    ORG expr          continue assembling at this address
    name EQU expr     give a name to a value (fixed)
    name SET expr     give a name to a value (may be changed later)
    DB items          bytes: numbers, expressions and 'strings'
    DW items          16-bit words, low byte first
    DS expr           reserve this many bytes (no data)
    INCLUDE file      read another source file here, as if its lines were written here
                      (the name may be in quotes; it is found next to the file that
                      includes it)
    END [expr]        end of the source; optional start address

Pass 1 works out the address of every line, so labels can be used before they are
defined. Pass 2 produces the bytes. Instructions are encoded from the opcode table
in cpu8080/opcodes.py, the same table the disassembler and the CPU tests use.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from cpu8080.opcodes import OPCODES, OPERAND_SIZES, OpInfo

from .expressions import ExpressionError, evaluate, is_string, string_value

DIRECTIVES = {"ORG", "EQU", "SET", "DB", "DW", "DS", "INCLUDE", "END"}
REGISTER_NAMES = {"A", "B", "C", "D", "E", "H", "L", "M", "SP", "PSW"}

# Encoding templates: mnemonic name -> its documented opcodes ("MVI" -> MVI B,d8 ... MVI A,d8).
TEMPLATES: dict[str, list[OpInfo]] = {}
for _op in OPCODES:
    if _op.documented:
        TEMPLATES.setdefault(_op.name, []).append(_op)
MNEMONICS = set(TEMPLATES)
RESERVED = MNEMONICS | DIRECTIVES | REGISTER_NAMES

_LABEL = re.compile(r"\s*([A-Za-z_?@.][A-Za-z0-9_?@.]*)\s*:")


class AssemblyError(Exception):
    """One or more errors in the source. `errors` lists them, each with its line number."""

    def __init__(self, errors: list[str]) -> None:
        super().__init__("\n".join(errors))
        self.errors = errors


class _LineError(Exception):
    pass


@dataclass
class Line:
    number: int                 # 1-based line number in its file
    text: str                   # the source line, as written
    label: str | None = None
    op: str | None = None       # mnemonic or directive, upper case
    operands: list[str] = field(default_factory=list)
    file: str | None = None     # the file it is in (None: the source given as text)

    def where(self) -> str:
        return f"{self.file} line {self.number}" if self.file else f"line {self.number}"


@dataclass
class ListingLine:
    line: Line
    address: int | None = None  # where the line's bytes go (None: no address)
    data: bytes = b""
    value: int | None = None    # for EQU and SET lines


@dataclass
class Program:
    memory: dict[int, int]      # address -> byte, for every byte produced
    symbols: dict[str, int]
    listing: list[ListingLine]
    start: int                  # END operand, or the lowest address

    def image(self) -> tuple[int, bytes]:
        """(first address, bytes): one block from the lowest to the highest byte produced.

        Gaps (from DS or ORG) are filled with zeros.
        """
        if not self.memory:
            return 0, b""
        low, high = min(self.memory), max(self.memory)
        return low, bytes(self.memory.get(a, 0) for a in range(low, high + 1))


# --- Reading lines ----------------------------------------------------------------------


def _strip_comment(text: str) -> str:
    """Remove a ';' comment, but not a ';' inside quotes."""
    quote = None
    for i, char in enumerate(text):
        if quote:
            if char == quote:
                quote = None
        elif char in "'\"":
            quote = char
        elif char == ";":
            return text[:i]
    return text


def split_operands(text: str) -> list[str]:
    """Split on commas, except inside quotes or parentheses."""
    parts, current, quote, depth = [], "", None, 0
    for char in text:
        if quote:
            if char == quote:
                quote = None
        elif char in "'\"":
            quote = char
        elif char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        elif char == "," and depth == 0:
            parts.append(current.strip())
            current = ""
            continue
        current += char
    if current.strip() or parts:
        parts.append(current.strip())
    return parts


def parse_line(number: int, text: str) -> Line:
    line = Line(number, text)
    code = _strip_comment(text).rstrip()
    if not code.strip():
        return line
    rest = code
    if match := _LABEL.match(code):  # LABEL:
        line.label, rest = match.group(1).upper(), code[match.end():]
    else:
        words = code.split(None, 2)
        first = words[0].upper()
        second = words[1].upper() if len(words) > 1 else ""
        in_column_1 = not code[0].isspace()
        if (in_column_1 and first not in MNEMONICS | DIRECTIVES) or second in ("EQU", "SET"):
            line.label = first
            rest = code.split(None, 1)[1] if len(words) > 1 else ""
    words = rest.split(None, 1)
    if words:
        line.op = words[0].upper()
        line.operands = split_operands(words[1]) if len(words) > 1 else []
    return line


# --- The assembler ----------------------------------------------------------------------


class _Assembler:
    def __init__(self, source: str, path: Path | None) -> None:
        self.lines: list[Line] = []
        self.symbols: dict[str, int] = {}
        self.redefinable: set[str] = set()
        self.errors: list[str] = []
        self.memory: dict[int, int] = {}
        self.listing: list[ListingLine] = []
        self.start: int | None = None
        name = PurePosixPath(path.name) if path else None
        self.read(source, path, name, (path.resolve(),) if path else ())

    def error(self, line: Line, message: str) -> None:
        self.errors.append(f"{line.where()}: {message}\n    {line.text.strip()}")

    # Reading the source, and the files it includes ------------------------------------

    def read(self, source: str, path: Path | None, name: PurePosixPath | None,
             open_files: tuple[Path, ...]) -> None:
        """Add the lines of `source` (from `path`, shown as `name`), each INCLUDE followed
        by the lines of its file. `open_files` are the files being read, to catch loops."""
        for number, text in enumerate(source.splitlines(), start=1):
            line = parse_line(number, text)
            line.file = str(name) if name else None
            self.lines.append(line)
            if line.op == "INCLUDE":
                try:
                    self.include(line, path, name, open_files)
                except _LineError as error:
                    self.error(line, str(error))

    def include(self, line: Line, path: Path | None, name: PurePosixPath | None,
                open_files: tuple[Path, ...]) -> None:
        if line.label:
            raise _LineError("INCLUDE cannot have a label")
        self.operand_count(line, 1, 1)
        given = line.operands[0]
        if is_string(given):
            given = string_value(given)
        # It is found next to the file that includes it (or in the current directory).
        target = (path.parent if path else Path()) / given
        if target.resolve() in open_files:
            raise _LineError(f"{given} would include itself")
        try:
            source = target.read_text(encoding="latin-1")
        except OSError as error:
            raise _LineError(f"cannot read {given}: {error.strerror}") from None
        shown = (name.parent if name else PurePosixPath()) / given.replace("\\", "/")
        self.read(source, target, shown, open_files + (target.resolve(),))

    def value(self, text: str, here: int) -> int:
        def lookup(name: str) -> int:
            if name in self.symbols:
                return self.symbols[name]
            if name in REGISTER_NAMES:
                raise ExpressionError(f"{name} is a register, but a number is needed here")
            raise ExpressionError(f"undefined symbol: {name}")
        try:
            return evaluate(text, lookup, here)
        except ExpressionError as error:
            raise _LineError(str(error)) from None

    def define(self, line: Line, name: str, value: int, redefinable: bool = False) -> None:
        if name in RESERVED:
            raise _LineError(f"{name} is a reserved word and cannot be used as a name")
        if name in self.symbols and not (redefinable and name in self.redefinable):
            raise _LineError(f"{name} is already defined (only names made with SET can change)")
        self.symbols[name] = value
        if redefinable:
            self.redefinable.add(name)

    def operand_count(self, line: Line, minimum: int, maximum: int) -> None:
        if not minimum <= len(line.operands) <= maximum:
            wanted = str(minimum) if minimum == maximum else f"{minimum} to {maximum}"
            raise _LineError(f"{line.op} needs {wanted} operand(s), got {len(line.operands)}")

    # Pass 1: addresses of every label ----------------------------------------------------

    def pass1(self) -> None:
        here = 0
        for line in self.lines:
            try:
                if line.op in ("EQU", "SET"):
                    if not line.label:
                        raise _LineError(f"{line.op} needs a name")
                    self.operand_count(line, 1, 1)
                    self.define(line, line.label, self.value(line.operands[0], here),
                                redefinable=line.op == "SET")
                    continue
                if line.label:
                    self.define(line, line.label, here)
                if line.op == "END":
                    break
                if line.op == "ORG":
                    self.operand_count(line, 1, 1)
                    here = self.value(line.operands[0], here)
                elif line.op and line.op != "INCLUDE":  # (an INCLUDE's lines follow it)
                    here = (here + self.size(line, here)) & 0xFFFF
            except _LineError as error:
                self.error(line, str(error))

    def size(self, line: Line, here: int) -> int:
        match line.op:
            case "DB":
                return sum(len(string_value(item)) if is_string(item) else 1 for item in line.operands)
            case "DW":
                return 2 * len(line.operands)
            case "DS":
                self.operand_count(line, 1, 1)
                return self.value(line.operands[0], here)
        if line.op not in TEMPLATES:
            raise _LineError(f"unknown instruction: {line.op}")
        return TEMPLATES[line.op][0].size

    # Pass 2: the bytes --------------------------------------------------------------------

    def pass2(self) -> None:
        here = 0
        for line in self.lines:
            entry = ListingLine(line)
            self.listing.append(entry)
            try:
                if line.op in ("EQU", "SET"):
                    entry.value = self.value(line.operands[0], here)
                    self.symbols[line.label] = entry.value  # SET may change it between uses
                    continue
                if line.op == "END":
                    if line.operands:
                        self.start = self.value(line.operands[0], here)
                    break
                if line.op == "ORG":
                    here = self.value(line.operands[0], here)
                    entry.address = here
                    continue
                if line.op == "INCLUDE":
                    continue
                if not line.op:
                    if line.label:
                        entry.address = here
                    continue
                entry.address = here
                if line.op == "DS":
                    here = (here + self.value(line.operands[0], here)) & 0xFFFF
                    continue
                entry.data = self.encode(line, here)
                for i, byte in enumerate(entry.data):
                    self.memory[(here + i) & 0xFFFF] = byte
                here = (here + len(entry.data)) & 0xFFFF
            except _LineError as error:
                self.error(line, str(error))

    def encode(self, line: Line, here: int) -> bytes:
        match line.op:
            case "DB":
                self.operand_count(line, 1, 1000)
                data = bytearray()
                for item in line.operands:
                    if is_string(item):
                        data += string_value(item.strip()).encode("latin-1")
                    else:
                        data.append(self.byte(self.value(item, here), item))
                return bytes(data)
            case "DW":
                self.operand_count(line, 1, 1000)
                return b"".join(self.value(item, here).to_bytes(2, "little") for item in line.operands)
            case "RST":
                self.operand_count(line, 1, 1)
                n = self.value(line.operands[0], here)
                if not 0 <= n <= 7:
                    raise _LineError(f"RST needs a number from 0 to 7, got {n}")
                return bytes([0xC7 | n << 3])
        return self.encode_instruction(line, here)

    def byte(self, value: int, text: str) -> int:
        """A value for an 8-bit field. -128..255 is fine (the high byte must be 00H or FFH)."""
        if value > 0xFF and value < 0xFF00:
            raise _LineError(f"value does not fit in 8 bits: {text} = {value:04X}H")
        return value & 0xFF

    def encode_instruction(self, line: Line, here: int) -> bytes:
        templates = TEMPLATES[line.op]
        given = [operand.upper() for operand in line.operands]
        counts = {len(_template_operands(t)) for t in templates}
        if len(given) not in counts:
            raise _LineError(f"{line.op} needs {' or '.join(map(str, sorted(counts)))} operand(s), "
                             f"got {len(given)} (for example: {_example(templates[0])})")
        for template in templates:
            pattern = _template_operands(template)
            if len(pattern) != len(given):
                continue
            if all(p in OPERAND_SIZES or p == g for p, g in zip(pattern, given)):
                data = bytearray([template.code])
                for p, text in zip(pattern, line.operands):
                    if p in ("d8", "p8"):
                        data.append(self.byte(self.value(text, here), text))
                    elif p in ("d16", "a16"):
                        data += self.value(text, here).to_bytes(2, "little")
                return bytes(data)
        raise _LineError(f"invalid operands for {line.op}: {', '.join(line.operands)} "
                         f"(for example: {_example(templates[0])})")


def _template_operands(op: OpInfo) -> list[str]:
    _, _, operands = op.mnemonic.partition(" ")
    return operands.split(",") if operands else []


def _example(op: OpInfo) -> str:
    return op.mnemonic.replace("d16", "1234H").replace("a16", "1234H").replace("d8", "12H").replace("p8", "01H")


def assemble(source: str, path: Path | str | None = None) -> Program:
    """Assemble 8080 source text. Raises AssemblyError listing every error found.

    `path` is the file the source came from: INCLUDE looks for files next to it, and
    errors name it. Without it, INCLUDE looks in the current directory.
    """
    assembler = _Assembler(source, Path(path) if path is not None else None)
    assembler.pass1()
    if not assembler.errors:
        assembler.pass2()
    if assembler.errors:
        raise AssemblyError(assembler.errors)
    start = assembler.start if assembler.start is not None else min(assembler.memory, default=0)
    return Program(assembler.memory, assembler.symbols, assembler.listing, start)


def assemble_file(path: Path | str) -> Program:
    """Assemble a source file, and the files it includes."""
    return assemble(Path(path).read_text(encoding="latin-1"), path)


def listing_lines(program: Program) -> list[tuple[int | None, str]]:
    """The listing as (address, text) pairs. The address is set on the first line of each
    source line that produced bytes, so a viewer can find the line for an address."""
    out: list[tuple[int | None, str]] = []
    for entry in program.listing:
        source = entry.line.text.expandtabs(8)
        if entry.value is not None:
            out.append((None, f" ={entry.value:04X}              {source}"))
        elif entry.address is None:
            out.append((None, f"{'':20}{source}"))
        else:
            chunks = [entry.data[i:i + 4] for i in range(0, len(entry.data), 4)] or [b""]
            for i, chunk in enumerate(chunks):
                address = (entry.address + 4 * i) & 0xFFFF
                hex_bytes = " ".join(f"{b:02X}" for b in chunk)
                text = f"{address:04X}  {hex_bytes:<12}  {source if i == 0 else ''}".rstrip()
                out.append((entry.address if i == 0 and entry.data else None, text))
    return out


def format_listing(program: Program, show_symbols: bool = True) -> str:
    """The classic listing: address, bytes, and the source line they came from."""
    out = [text for _, text in listing_lines(program)]
    if show_symbols and program.symbols:
        out.append("")
        out.append("Symbols:")
        out += [f"  {name:<12} {value:04X}" for name, value in sorted(program.symbols.items())]
    return "\n".join(out)
