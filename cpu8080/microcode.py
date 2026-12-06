"""Microcode: the T-state-by-T-state program for each 8080 opcode.

A program is a tuple of machine cycles (M1, M2, ...). Each machine cycle gives
its bus cycle kind and the micro-operations for each of its T-states.

M1 always starts with the same three T-states, the opcode fetch, because the CPU
does not know the opcode until the end of T3. The instruction's own work starts
at M1 T4.

The transfers follow Intel's instruction table (8080 Microcomputer Systems
User's Manual, Table 2-2), with two simplifications that cannot be seen at the
pins. See docs/design.md, "Internal timing".
"""

import dataclasses

from .alu import FLAG_CY, AluOp
from .opcodes import CONDITIONS, OPCODES, REGISTERS
from .signals import (
    IDLE,
    Addr,
    Alu,
    BusCycle,
    Cond,
    Dec,
    Halt,
    IfCond,
    Inc,
    MachineCycle,
    MicroOp,
    Move,
    Read,
    SetInte,
    Swap,
    Vector,
    Write,
)

type Program = tuple[MachineCycle, ...]
type State = MicroOp | tuple[MicroOp, ...]

MEM_READ, MEM_WRITE = BusCycle.MEM_READ, BusCycle.MEM_WRITE
STACK_READ, STACK_WRITE = BusCycle.STACK_READ, BusCycle.STACK_WRITE

FETCH_STATES: tuple[tuple[MicroOp, ...], ...] = (
    (Addr("PC"),),  # T1  PC OUT STATUS
    (Inc("PC"),),   # T2  PC = PC + 1
    (Read("IR"),),  # T3  INST -> IR
)
FETCH_CYCLE = MachineCycle(BusCycle.FETCH, FETCH_STATES)

# M1 T1-T3 when an interrupt has been accepted: PC goes out on the address bus but is not
# incremented, and the opcode comes from the interrupting device (an RST n), not from memory.
# The rest of the instruction is the normal microcode, so RST's push uses the PC of the
# instruction that was about to run.
INTA_STATES: tuple[tuple[MicroOp, ...], ...] = (
    (Addr("PC"),),  # T1  PC OUT STATUS (with INTA)
    IDLE,           # T2  (no PC = PC + 1)
    (Read("IR"),),  # T3  INST -> IR, from the device
)
INTA_CYCLE = MachineCycle(BusCycle.INT_ACK, INTA_STATES)

# Register pairs as the opcodes name them, and their 16-bit / 8-bit register names.
PAIR_16 = {"B": "BC", "D": "DE", "H": "HL", "SP": "SP"}
PAIR_HALVES = {"B": ("B", "C"), "D": ("D", "E"), "H": ("H", "L"),
               "SP": ("SPH", "SPL"), "PSW": ("A", "F")}


# --- Building blocks -------------------------------------------------------------------


def _states(states: tuple[State, ...]) -> tuple[tuple[MicroOp, ...], ...]:
    return tuple(s if isinstance(s, tuple) else (s,) for s in states)


def cycle(bus: BusCycle, *states: State) -> MachineCycle:
    """A machine cycle. Each state is one micro-op, a tuple of micro-ops, or IDLE."""
    return MachineCycle(bus, _states(states))


def fetch(*states: State) -> MachineCycle:
    """M1: the shared opcode fetch (T1-T3) followed by this instruction's T4 (and T5)."""
    return MachineCycle(BusCycle.FETCH, FETCH_STATES + _states(states))


def next_byte(dst: str, *then: MicroOp) -> MachineCycle:
    """Read the next program byte (B2 or B3) into dst."""
    return cycle(MEM_READ, Addr("PC"), Inc("PC"), (Read(dst), *then))


def only_if_taken(*cycles: MachineCycle) -> tuple[MachineCycle, ...]:
    """Mark machine cycles that run only when the instruction's condition is true."""
    return tuple(dataclasses.replace(c, only_if_cond=True) for c in cycles)


def _push_pc_and_jump() -> tuple[MachineCycle, ...]:
    """M4-M5 of CALL: push the return address, then jump to WZ."""
    return (cycle(STACK_WRITE, Addr("SP"), Dec("SP"), Write("PCH")),
            cycle(STACK_WRITE, Addr("SP"), IDLE, (Write("PCL"), Move("PC", "WZ"))))


def _pop_pc() -> tuple[MachineCycle, ...]:
    """M2-M3 of RET: pop the return address into WZ, then jump to it."""
    return (cycle(STACK_READ, Addr("SP"), Inc("SP"), Read("Z")),
            cycle(STACK_READ, Addr("SP"), Inc("SP"), (Read("W"), Move("PC", "WZ"))))


# --- Data transfer ---------------------------------------------------------------------


def mov(dst: str, src: str) -> Program:
    if src == "M":  # MOV r,M
        return (fetch(IDLE), cycle(MEM_READ, Addr("HL"), IDLE, Read(dst)))
    if dst == "M":  # MOV M,r
        return (fetch(Move("TMP", src)), cycle(MEM_WRITE, Addr("HL"), IDLE, Write("TMP")))
    return (fetch(Move("TMP", src), Move(dst, "TMP")),)


def mvi(dst: str) -> Program:
    if dst == "M":
        return (fetch(IDLE), next_byte("TMP"), cycle(MEM_WRITE, Addr("HL"), IDLE, Write("TMP")))
    return (fetch(IDLE), next_byte(dst))


def lxi(pair: str) -> Program:
    high, low = PAIR_HALVES[pair]
    return (fetch(IDLE), next_byte(low), next_byte(high))


def lda() -> Program:
    return (fetch(IDLE), next_byte("Z"), next_byte("W"), cycle(MEM_READ, Addr("WZ"), IDLE, Read("A")))


def sta() -> Program:
    return (fetch(IDLE), next_byte("Z"), next_byte("W"), cycle(MEM_WRITE, Addr("WZ"), IDLE, Write("A")))


def lhld() -> Program:
    return (fetch(IDLE), next_byte("Z"), next_byte("W"),
            cycle(MEM_READ, Addr("WZ"), Inc("WZ"), Read("L")),
            cycle(MEM_READ, Addr("WZ"), IDLE, Read("H")))


def shld() -> Program:
    return (fetch(IDLE), next_byte("Z"), next_byte("W"),
            cycle(MEM_WRITE, Addr("WZ"), Inc("WZ"), Write("L")),
            cycle(MEM_WRITE, Addr("WZ"), IDLE, Write("H")))


def ldax(pair: str) -> Program:
    return (fetch(IDLE), cycle(MEM_READ, Addr(PAIR_16[pair]), IDLE, Read("A")))


def stax(pair: str) -> Program:
    return (fetch(IDLE), cycle(MEM_WRITE, Addr(PAIR_16[pair]), IDLE, Write("A")))


def xchg() -> Program:
    return (fetch(Swap("HL", "DE")),)


# --- Arithmetic and logic --------------------------------------------------------------


def _alu_target(op: AluOp) -> str | None:
    return None if op is AluOp.CMP else "A"  # CMP keeps only the flags


def alu_register(op: AluOp, src: str) -> Program:
    """ADD ADC SUB SBB ANA XRA ORA CMP with a register or M."""
    if src == "M":
        return (fetch(IDLE),
                cycle(MEM_READ, Addr("HL"), IDLE, (Read("TMP"), Alu(op, _alu_target(op)))))
    return (fetch((Move("TMP", src), Alu(op, _alu_target(op)))),)


def alu_immediate(op: AluOp) -> Program:
    """ADI ACI SUI SBI ANI XRI ORI CPI."""
    return (fetch(IDLE), next_byte("TMP", Alu(op, _alu_target(op))))


def inr_dcr(op: AluOp, reg: str) -> Program:
    if reg == "M":
        return (fetch(IDLE),
                cycle(MEM_READ, Addr("HL"), IDLE, (Read("TMP"), Alu(op, "TMP"))),
                cycle(MEM_WRITE, Addr("HL"), IDLE, Write("TMP")))
    return (fetch(Move("TMP", reg), Alu(op, reg)),)


def inx(pair: str) -> Program:
    return (fetch(IDLE, Inc(PAIR_16[pair])),)


def dcx(pair: str) -> Program:
    return (fetch(IDLE, Dec(PAIR_16[pair])),)


def dad(pair: str) -> Program:
    """HL = HL + pair, as two 8-bit additions on internal (bus idle) cycles. Only CY changes."""
    high, low = PAIR_HALVES[pair]
    return (fetch(IDLE),
            cycle(BusCycle.BUS_IDLE, Move("TMP", low), IDLE, Alu(AluOp.ADD, "L", a="L", flags=FLAG_CY)),
            cycle(BusCycle.BUS_IDLE, Move("TMP", high), IDLE, Alu(AluOp.ADC, "H", a="H", flags=FLAG_CY)))


def accumulator(op: AluOp) -> Program:
    """RLC RRC RAL RAR DAA CMA STC CMC."""
    target = None if op in (AluOp.STC, AluOp.CMC) else "A"
    return (fetch(Alu(op, target)),)


# --- Branch ----------------------------------------------------------------------------


def jmp() -> Program:
    return (fetch(IDLE), next_byte("Z"), next_byte("W", Move("PC", "WZ")))


def jmp_if(cc: str) -> Program:
    return (fetch(Cond(cc)), next_byte("Z"), next_byte("W", IfCond(Move("PC", "WZ"))))


def call() -> Program:
    return (fetch(Dec("SP"), IDLE), next_byte("Z"), next_byte("W"), *_push_pc_and_jump())


def call_if(cc: str) -> Program:
    return (fetch((Cond(cc), IfCond(Dec("SP"))), IDLE), next_byte("Z"), next_byte("W"),
            *only_if_taken(*_push_pc_and_jump()))


def ret() -> Program:
    return (fetch(IDLE), *_pop_pc())


def ret_if(cc: str) -> Program:
    return (fetch(Cond(cc), IDLE), *only_if_taken(*_pop_pc()))


def rst() -> Program:
    return (fetch(Dec("SP"), IDLE),
            cycle(STACK_WRITE, Addr("SP"), Dec("SP"), Write("PCH")),
            cycle(STACK_WRITE, Addr("SP"), Vector(), (Write("PCL"), Move("PC", "WZ"))))


def pchl() -> Program:
    return (fetch(IDLE, Move("PC", "HL")),)


# --- Stack -----------------------------------------------------------------------------


def push(pair: str) -> Program:
    high, low = PAIR_HALVES[pair]
    return (fetch(Dec("SP"), IDLE),
            cycle(STACK_WRITE, Addr("SP"), Dec("SP"), Write(high)),
            cycle(STACK_WRITE, Addr("SP"), IDLE, Write(low)))


def pop(pair: str) -> Program:
    high, low = PAIR_HALVES[pair]
    return (fetch(IDLE),
            cycle(STACK_READ, Addr("SP"), Inc("SP"), Read(low)),
            cycle(STACK_READ, Addr("SP"), Inc("SP"), Read(high)))


def xthl() -> Program:
    """Exchange HL with the top of the stack: L <-> (SP), H <-> (SP+1)."""
    return (fetch(IDLE),
            cycle(STACK_READ, Addr("SP"), Inc("SP"), Read("Z")),
            cycle(STACK_READ, Addr("SP"), IDLE, Read("W")),
            cycle(STACK_WRITE, Addr("SP"), Dec("SP"), Write("H")),
            cycle(STACK_WRITE, Addr("SP"), IDLE, Write("L"), IDLE, Move("HL", "WZ")))


def sphl() -> Program:
    return (fetch(IDLE, Move("SP", "HL")),)


# --- Input/output and machine control --------------------------------------------------


def in_port() -> Program:
    """The port number goes to both W and Z, so it appears on both halves of the address bus."""
    return (fetch(IDLE), next_byte("Z", Move("W", "Z")),
            cycle(BusCycle.IO_READ, Addr("WZ"), IDLE, Read("A")))


def out_port() -> Program:
    return (fetch(IDLE), next_byte("Z", Move("W", "Z")),
            cycle(BusCycle.IO_WRITE, Addr("WZ"), IDLE, Write("A")))


def nop() -> Program:
    return (fetch(IDLE),)


def hlt() -> Program:
    return (fetch(IDLE), cycle(BusCycle.HALT_ACK, Addr("PC"), IDLE, Halt()))


def ei() -> Program:
    return (fetch(SetInte(True)),)


def di() -> Program:
    return (fetch(SetInte(False)),)


# --- The table, decoded from the opcode bits --------------------------------------------


def _build() -> tuple[Program, ...]:
    p: dict[int, Program] = {}

    # 00xxxxxx
    for i, pair in enumerate(("B", "D", "H", "SP")):
        p[0x01 | i << 4] = lxi(pair)
        p[0x03 | i << 4] = inx(pair)
        p[0x09 | i << 4] = dad(pair)
        p[0x0B | i << 4] = dcx(pair)
    for i, pair in enumerate(("B", "D")):
        p[0x02 | i << 4] = stax(pair)
        p[0x0A | i << 4] = ldax(pair)
    p[0x22], p[0x2A], p[0x32], p[0x3A] = shld(), lhld(), sta(), lda()
    for i, reg in enumerate(REGISTERS):
        p[0x04 | i << 3] = inr_dcr(AluOp.INR, reg)
        p[0x05 | i << 3] = inr_dcr(AluOp.DCR, reg)
        p[0x06 | i << 3] = mvi(reg)
        p[0x07 | i << 3] = accumulator(AluOp(8 + i))
    p[0x00] = nop()

    # 01dddsss
    for code in range(0x40, 0x80):
        p[code] = mov(REGISTERS[(code >> 3) & 7], REGISTERS[code & 7])
    p[0x76] = hlt()  # would be MOV M,M

    # 10ooosss
    for code in range(0x80, 0xC0):
        p[code] = alu_register(AluOp((code >> 3) & 7), REGISTERS[code & 7])

    # 11xxxxxx
    for i, cc in enumerate(CONDITIONS):
        p[0xC0 | i << 3] = ret_if(cc)
        p[0xC2 | i << 3] = jmp_if(cc)
        p[0xC4 | i << 3] = call_if(cc)
        p[0xC6 | i << 3] = alu_immediate(AluOp(i))
        p[0xC7 | i << 3] = rst()
    for i, pair in enumerate(("B", "D", "H", "PSW")):
        p[0xC1 | i << 4] = pop(pair)
        p[0xC5 | i << 4] = push(pair)
    p[0xC3], p[0xC9], p[0xCD] = jmp(), ret(), call()
    p[0xD3], p[0xDB] = out_port(), in_port()
    p[0xE3], p[0xE9], p[0xEB] = xthl(), pchl(), xchg()
    p[0xF3], p[0xF9], p[0xFB] = di(), sphl(), ei()

    # The undocumented opcodes run the same microcode as their documented twins.
    documented = {op.mnemonic: op.code for op in OPCODES if op.documented}
    for op in OPCODES:
        if not op.documented:
            p[op.code] = p[documented[op.mnemonic]]

    if sorted(p) != list(range(256)):
        raise ValueError(f"microcode missing for: {sorted(set(range(256)) - set(p))}")
    return tuple(p[code] for code in range(256))


PROGRAMS: tuple[Program, ...] = _build()
"""Microcode for every opcode, indexed by opcode."""
