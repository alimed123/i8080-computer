"""Control signals: the micro-operations the control unit sends to the datapath.

In every T-state the control unit outputs a few micro-operations, and the datapath
carries them out. Each class below is one group of control lines. Its fields are
select inputs (which register, which ALU operation). In VHDL this file becomes
the control-word record.

The micro-operations follow the notation of Intel's instruction table
(8080 Microcomputer Systems User's Manual, Table 2-2):

    Intel                 here
    PC OUT STATUS         Addr("PC")
    PC = PC + 1           Inc("PC")
    B2 -> Z               Read("Z")
    (TMP) -> DATA BUS     Write("TMP")
    (SSS) -> TMP          Move("TMP", "C")
    (ACT)+(TMP) -> A      Alu(AluOp.ADD, "A")
    JUDGE CONDITION       Cond("NZ")
    X                     IDLE

Register names:
    8-bit   A F TMP IR  B C D E H L  W Z  SPH SPL  PCH PCL
    16-bit  BC DE HL WZ SP PC

Micro-operations in one T-state run in the order listed, and a later one may use
a value an earlier one produced. In hardware that is a combinational path inside
one clock, for example data bus -> ALU -> A.
"""

from dataclasses import dataclass
from enum import Enum

from .alu import FLAGS_ALL, AluOp


class BusCycle(Enum):
    """The kind of machine cycle, as the 8080 announces it in its status byte at T1.

    The system controller (an 8228 on real boards) turns this into one strobe.
    Read strobes are active in T2 and T3, write strobes in T3.
    """

    FETCH = "fetch"              # M1: read an opcode
    INT_ACK = "int ack"          # M1 of an interrupt: the opcode comes from the interrupting device
    MEM_READ = "mem read"
    MEM_WRITE = "mem write"
    STACK_READ = "stack read"    # a memory read with the address from SP
    STACK_WRITE = "stack write"  # a memory write with the address from SP
    IO_READ = "io read"
    IO_WRITE = "io write"
    HALT_ACK = "halt ack"        # M2 of HLT: no strobe
    BUS_IDLE = "bus idle"        # internal-only cycle (M2 and M3 of DAD)
    HALTED = "halted"            # a wait state while halted, not a real machine cycle

    def strobe_at(self, t: int) -> str | None:
        """The strobe active during T-state t (1-based) of this cycle, if any."""
        return _STROBES.get((self, t))


_READ_STROBES = {BusCycle.FETCH: "MEMR", BusCycle.MEM_READ: "MEMR",
                 BusCycle.STACK_READ: "MEMR", BusCycle.IO_READ: "IOR", BusCycle.INT_ACK: "INTA"}
_WRITE_STROBES = {BusCycle.MEM_WRITE: "MEMW", BusCycle.STACK_WRITE: "MEMW",
                  BusCycle.IO_WRITE: "IOW"}
_STROBES = (
    {(cycle, t): name for cycle, name in _READ_STROBES.items() for t in (2, 3)}
    | {(cycle, 3): name for cycle, name in _WRITE_STROBES.items()}
)
READ_CYCLES = frozenset(_READ_STROBES)
WRITE_CYCLES = frozenset(_WRITE_STROBES)


@dataclass(frozen=True, slots=True)
class Addr:
    """T1: put a register pair on the address bus."""

    pair: str

    def __str__(self) -> str:
        return f"{self.pair}->ADDR"


@dataclass(frozen=True, slots=True)
class Inc:
    """Add 1 to a register pair (the 16-bit incrementer)."""

    pair: str

    def __str__(self) -> str:
        return f"{self.pair}+1->{self.pair}"


@dataclass(frozen=True, slots=True)
class Dec:
    """Subtract 1 from a register pair (the 16-bit decrementer)."""

    pair: str

    def __str__(self) -> str:
        return f"{self.pair}-1->{self.pair}"


@dataclass(frozen=True, slots=True)
class Read:
    """T3 of a read cycle: data bus -> 8-bit register."""

    dst: str

    def __str__(self) -> str:
        return f"DATA->{self.dst}"


@dataclass(frozen=True, slots=True)
class Write:
    """T3 of a write cycle: 8-bit register -> data bus."""

    src: str

    def __str__(self) -> str:
        return f"{self.src}->DATA"


@dataclass(frozen=True, slots=True)
class Move:
    """Internal copy between two registers, or between two register pairs."""

    dst: str
    src: str

    def __str__(self) -> str:
        return f"{self.src}->{self.dst}"


@dataclass(frozen=True, slots=True)
class Swap:
    """Exchange two register pairs in one step (XCHG)."""

    x: str
    y: str

    def __str__(self) -> str:
        return f"{self.x}<->{self.y}"


_UNARY_ON_A = {AluOp.RLC, AluOp.RRC, AluOp.RAL, AluOp.RAR, AluOp.DAA, AluOp.CMA}
_UNARY_ON_TMP = {AluOp.INR, AluOp.DCR}
_FLAGS_ONLY = {AluOp.STC, AluOp.CMC}


@dataclass(frozen=True, slots=True)
class Alu:
    """Run the ALU and write the result to dst (None: keep only the flags).

    As on the 8080, the ALU's second input is always TMP; the first input is A,
    except for DAD, which adds into L and H. `flags` selects which flag bits are
    updated (DAD updates only CY).
    """

    op: AluOp
    dst: str | None
    a: str = "A"
    flags: int = FLAGS_ALL

    def __str__(self) -> str:
        target = self.dst or "F"
        if self.op in _UNARY_ON_A:
            return f"{self.op.name}({self.a})->{target}"
        if self.op in _UNARY_ON_TMP:
            return f"{self.op.name}(TMP)->{target}"
        if self.op in _FLAGS_ONLY:
            return f"{self.op.name}->F"
        return f"{self.op.name}({self.a},TMP)->{target}"


@dataclass(frozen=True, slots=True)
class Cond:
    """Test a condition (NZ Z NC C PO PE P M) on the flags and latch the result.

    Intel's "JUDGE CONDITION". IfCond micro-ops and conditional machine cycles use it.
    """

    cc: str

    def __str__(self) -> str:
        return f"COND({self.cc})"


@dataclass(frozen=True, slots=True)
class IfCond:
    """Run the inner micro-operation only if the last Cond was true."""

    inner: "MicroOp"  # quoted: MicroOp is defined below (needed before Python 3.14)

    def __str__(self) -> str:
        return f"{self.inner} if COND"


@dataclass(frozen=True, slots=True)
class Vector:
    """Load the restart address for RST n into WZ: W = 0, Z = IR AND 38H (that is, 8 * n)."""

    def __str__(self) -> str:
        return "RST VECTOR->WZ"


@dataclass(frozen=True, slots=True)
class SetInte:
    """Set or clear the interrupt enable flip-flop (EI, DI).

    EI takes effect only after the next instruction: an interrupt is never accepted at
    the end of the EI itself. (That is what makes "EI / HLT" safe.)
    """

    enable: bool

    def __str__(self) -> str:
        return f"{int(self.enable)}->INTE"


@dataclass(frozen=True, slots=True)
class Halt:
    """Enter the halt state (end of HLT)."""

    def __str__(self) -> str:
        return "HALT"


type MicroOp = Addr | Inc | Dec | Read | Write | Move | Swap | Alu | Cond | IfCond | Vector | SetInte | Halt

IDLE: tuple[MicroOp, ...] = ()
"""A T-state with no micro-operations (Intel's "X": the state exists, used only for decoding)."""


@dataclass(frozen=True, slots=True)
class MachineCycle:
    """One machine cycle: its bus cycle kind, and the micro-operations for each T-state.

    A cycle with only_if_cond=True runs only if the last Cond was true. If it was false,
    the instruction ends before this cycle (conditional CALL and RET).
    """

    bus: BusCycle
    states: tuple[tuple[MicroOp, ...], ...]
    only_if_cond: bool = False
