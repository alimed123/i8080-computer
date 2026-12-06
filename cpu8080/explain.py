"""Plain-English descriptions: what an instruction means, and what running it changed.

Used by the demo, and later by the GUI.
"""

from collections.abc import Callable

from .alu import FLAG_AC, FLAG_CY, FLAG_P, FLAG_S, FLAG_Z, AluOp
from .cpu import CPU, Tick
from .opcodes import OPCODES, disassemble, hex_literal
from .signals import Alu, BusCycle, Dec, Halt, IfCond, Inc, MicroOp, Move, Read, Swap

_PAIRS = {"B": "BC", "D": "DE", "H": "HL", "SP": "SP", "PSW": "A and the flags"}
_CONDITIONS = {"NZ": "if not zero", "Z": "if zero", "NC": "if no carry", "C": "if carry",
               "PO": "if parity odd", "PE": "if parity even", "P": "if plus", "M": "if minus"}
_ALU = {"ADD": "A + {}", "ADC": "A + {} + carry", "SUB": "A - {}", "SBB": "A - {} - borrow",
        "ANA": "A AND {}", "XRA": "A XOR {}", "ORA": "A OR {}"}
_IMMEDIATE_TO_ALU = {"ADI": "ADD", "ACI": "ADC", "SUI": "SUB", "SBI": "SBB",
                     "ANI": "ANA", "XRI": "XRA", "ORI": "ORA", "CPI": "CMP"}
_NO_OPERANDS = {
    "NOP": "do nothing",
    "HLT": "stop the CPU",
    "RET": "return from subroutine",
    "RLC": "rotate A left",
    "RRC": "rotate A right",
    "RAL": "rotate A left through carry",
    "RAR": "rotate A right through carry",
    "DAA": "adjust A to decimal (BCD)",
    "CMA": "A = NOT A",
    "STC": "carry = 1",
    "CMC": "carry = NOT carry",
    "XCHG": "swap HL and DE",
    "XTHL": "swap HL with the top of the stack",
    "SPHL": "SP = HL",
    "PCHL": "jump to the address in HL",
    "EI": "enable interrupts",
    "DI": "disable interrupts",
}
_FLAG_LETTERS = (("S", FLAG_S), ("Z", FLAG_Z), ("A", FLAG_AC), ("P", FLAG_P), ("C", FLAG_CY))
_WATCHED = ("A", "B", "C", "D", "E", "H", "L")


def _place(operand: str) -> str:
    return "memory[HL]" if operand == "M" else operand


def is_conditional(opcode: int) -> bool:
    """Jcc, Ccc and Rcc: J, C or R followed by a condition code."""
    name = OPCODES[opcode].name
    return name[0] in "JCR" and name[1:] in _CONDITIONS


def explain(read: Callable[[int], int], address: int) -> str:
    """What the instruction at `address` does, e.g. "HL = 0010H"."""
    text, _ = disassemble(read, address)
    name, _, rest = text.partition(" ")
    args = rest.split(",") if rest else []
    if name in _NO_OPERANDS:
        return _NO_OPERANDS[name]
    name = _IMMEDIATE_TO_ALU.get(name, name)
    if name in _ALU:
        return f"A = {_ALU[name].format(_place(args[0]))}"
    match name:
        case "CMP":
            return f"compare A with {_place(args[0])} (flags only)"
        case "MOV" | "MVI":
            return f"{_place(args[0])} = {_place(args[1])}"
        case "LXI":
            return f"{_PAIRS[args[0]]} = {args[1]}"
        case "INR":
            return f"{_place(args[0])} = {_place(args[0])} + 1"
        case "DCR":
            return f"{_place(args[0])} = {_place(args[0])} - 1"
        case "INX":
            return f"{_PAIRS[args[0]]} = {_PAIRS[args[0]]} + 1"
        case "DCX":
            return f"{_PAIRS[args[0]]} = {_PAIRS[args[0]]} - 1"
        case "DAD":
            return f"HL = HL + {_PAIRS[args[0]]}"
        case "LDAX":
            return f"A = memory[{_PAIRS[args[0]]}]"
        case "STAX":
            return f"memory[{_PAIRS[args[0]]}] = A"
        case "LDA":
            return f"A = memory[{args[0]}]"
        case "STA":
            return f"memory[{args[0]}] = A"
        case "LHLD":
            return f"load HL from {args[0]}"
        case "SHLD":
            return f"store HL at {args[0]}"
        case "PUSH":
            return f"push {_PAIRS[args[0]]} onto the stack"
        case "POP":
            return f"pop {_PAIRS[args[0]]} from the stack"
        case "JMP":
            return f"jump to {args[0]}"
        case "CALL":
            return f"call subroutine at {args[0]}"
        case "RST":
            return f"call {hex_literal(8 * int(args[0]), 4)} (restart {args[0]})"
        case "IN":
            return f"A = input from port {args[0]}"
        case "OUT":
            return f"send A to port {args[0]}"
    kind, condition = name[0], _CONDITIONS[name[1:]]
    match kind:
        case "J":
            return f"jump to {args[0]} {condition}"
        case "C":
            return f"call {args[0]} {condition}"
    return f"return {condition}"


def format_flags(flags: int) -> str:
    """S Z A P C, with a dot for each flag that is clear: "S...C"."""
    return "".join(letter if flags & bit else "." for letter, bit in _FLAG_LETTERS)


def snapshot(cpu: CPU) -> dict[str, int]:
    """The registers a program can see."""
    dp = cpu.datapath
    state = {name: dp.read8(name) for name in _WATCHED}
    state |= {"F": dp.f, "SP": dp.regs.read16("SP"), "PC": dp.regs.read16("PC")}
    return state


def _printable(value: int) -> str:
    return f" '{chr(value)}'" if 0x20 <= value < 0x7F else ""


# Register names used in micro-ops -> the registers a program can see. Internal ones
# (TMP, IR, W, Z, PC) map to nothing; PC is reported as "jumped to" instead.
_VISIBLE = {**{r: (r,) for r in _WATCHED}, "F": ("F",), "SP": ("SP",), "SPH": ("SP",),
            "SPL": ("SP",), "BC": ("B", "C"), "DE": ("D", "E"), "HL": ("H", "L")}


def _written(micro: MicroOp, before: dict[str, int], after: dict[str, int]) -> set[str]:
    """The visible registers a micro-op writes to."""
    match micro:
        case Read(dst) | Move(dst, _) | Inc(dst) | Dec(dst):
            return set(_VISIBLE.get(dst, ()))
        case Swap(x, y):
            return set(_VISIBLE.get(x, ()) + _VISIBLE.get(y, ()))
        case Alu(op, dst):
            flags = set() if op is AluOp.CMA else {"F"}  # CMA leaves the flags alone
            return set(_VISIBLE.get(dst or "", ())) | flags
        case IfCond(inner):  # it only ran if the condition was true, so look for a change
            return {r for r in _written(inner, before, after) if before[r] != after[r]}
    return set()


def changes(before: dict[str, int], after: dict[str, int], ticks: list[Tick]) -> str:
    """What one instruction wrote: registers, flags, memory and ports, and where it jumped."""
    fetches = (BusCycle.FETCH, BusCycle.INT_ACK)  # INT_ACK: an RST supplied by an interrupt
    opcode = next((t.data for t in ticks if t.bus in fetches and t.data is not None), None)
    if opcode is None:
        return "halted"
    written: set[str] = set()
    for tick in ticks:
        for micro in tick.ops:
            written |= _written(micro, before, after)
    parts = [f"A={after['A']:02X}"] if "A" in written else []
    for high, low in (("B", "C"), ("D", "E"), ("H", "L")):
        if high in written and low in written:
            parts.append(f"{high}{low}={after[high]:02X}{after[low]:02X}")
        else:
            parts += [f"{r}={after[r]:02X}" for r in (high, low) if r in written]
    if "SP" in written:
        parts.append(f"SP={after['SP']:04X}")
    if "F" in written:
        parts.append(f"flags={format_flags(after['F'])}")
    for tick in ticks:
        if tick.data is None:
            continue
        match tick.bus:
            case BusCycle.MEM_WRITE | BusCycle.STACK_WRITE:
                parts.append(f"[{tick.address:04X}]={tick.data:02X}")
            case BusCycle.IO_WRITE:
                parts.append(f"port {tick.address & 0xFF:02X} <- {tick.data:02X}{_printable(tick.data)}")
            case BusCycle.IO_READ:
                parts.append(f"port {tick.address & 0xFF:02X} -> {tick.data:02X}")
    next_address = (before["PC"] + OPCODES[opcode].size) & 0xFFFF
    if after["PC"] != next_address:
        parts.append(f"jumped to {after['PC']:04X}")
    elif is_conditional(opcode):
        parts.append("condition false, not taken")
    if any(isinstance(micro, Halt) for tick in ticks for micro in tick.ops):
        parts.append("CPU halted")
    return "  ".join(parts) or "nothing"
