"""The datapath: everything the control signals act on.

    register array   B C D E H L, W Z, SP, PC     (regfile.py)
    next to the ALU  A, F (flags), TMP
    control          IR (instruction register), condition latch, INTE
    bus interface    address latch, data bus

All 8-bit registers live in one dict, `r8`, shared with the register file.

compile_op() turns a micro-operation into a small Python function that carries it
out. Each micro-operation in the microcode is compiled once, when the program
starts (see control.py), so running a T-state is just calling a few ready-made
functions. Those functions are the only place the CPU's state changes, which is
what a clocked process does in VHDL.
"""

from collections.abc import Callable

from .alu import ALU_FUNCTIONS, FLAG_CY, FLAG_P, FLAG_S, FLAG_Z, FLAGS_FIXED_ONES, FLAGS_FIXED_ZEROS
from .bus import Bus
from .regfile import PAIRS, REGISTERS_8, RegisterFile
from .signals import (
    Addr,
    Alu,
    BusCycle,
    Cond,
    Dec,
    Halt,
    IfCond,
    Inc,
    MicroOp,
    Move,
    Read,
    SetInte,
    Swap,
    Vector,
    Write,
)

# Condition code -> (flag bit, value that makes the condition true)
CONDITION_TESTS = {
    "NZ": (FLAG_Z, False), "Z": (FLAG_Z, True),
    "NC": (FLAG_CY, False), "C": (FLAG_CY, True),
    "PO": (FLAG_P, False), "PE": (FLAG_P, True),
    "P": (FLAG_S, False), "M": (FLAG_S, True),
}

REGISTERS_8_ALL = frozenset(("A", "F", "TMP", "IR") + REGISTERS_8)


class Datapath:
    def __init__(self) -> None:
        self.r8: dict[str, int] = {}
        self.regs = RegisterFile(self.r8)
        self.reset()

    def reset(self) -> None:
        self.regs.reset()
        self.r8.update(A=0, F=FLAGS_FIXED_ONES, TMP=0, IR=0)
        self.address = 0              # address latch, drives A15-A0
        self.data: int | None = None  # the byte moved over the data bus this T-state
        self.cond = False             # result of the last Cond (JUDGE CONDITION)
        self.inte = False             # interrupt enable flip-flop (EI / DI)
        self.ei_delay = False         # EI just ran: no interrupt at the end of this instruction
        self.halted = False

    # --- Registers by name ---------------------------------------------------------

    def read8(self, name: str) -> int:
        if name not in REGISTERS_8_ALL:
            raise KeyError(name)
        return self.r8[name]

    def write8(self, name: str, value: int) -> None:
        if name not in REGISTERS_8_ALL:
            raise KeyError(name)
        value &= 0xFF
        if name == "F":  # bits 5 and 3 always read 0, bit 1 always reads 1
            value = (value & ~FLAGS_FIXED_ZEROS) | FLAGS_FIXED_ONES
        self.r8[name] = value

    @property
    def a(self) -> int:
        return self.r8["A"]

    @a.setter
    def a(self, value: int) -> None:
        self.r8["A"] = value & 0xFF

    @property
    def f(self) -> int:
        return self.r8["F"]

    @f.setter
    def f(self, value: int) -> None:
        self.r8["F"] = value & 0xFF

    @property
    def tmp(self) -> int:
        return self.r8["TMP"]

    @property
    def ir(self) -> int:
        return self.r8["IR"]


type Op = Callable[[Datapath, Bus], None]

_READ_FROM_MEMORY = frozenset((BusCycle.FETCH, BusCycle.MEM_READ, BusCycle.STACK_READ))
_WRITE_TO_MEMORY = frozenset((BusCycle.MEM_WRITE, BusCycle.STACK_WRITE))


def compile_op(micro: MicroOp, cycle: BusCycle) -> Op:
    """A function that carries out `micro` in a machine cycle of kind `cycle`.

    The values involved are always bytes already (from the bus, a register or the ALU),
    so no masking is needed except for 16-bit arithmetic and the flags' fixed bits.
    """
    match micro:
        case Addr(pair):
            high, low = PAIRS[pair]

            def op(dp: Datapath, bus: Bus) -> None:
                r = dp.r8
                dp.address = r[high] << 8 | r[low]

        case Inc(pair) | Dec(pair):
            high, low = PAIRS[pair]
            step = 1 if isinstance(micro, Inc) else -1

            def op(dp: Datapath, bus: Bus) -> None:
                r = dp.r8
                value = ((r[high] << 8 | r[low]) + step) & 0xFFFF
                r[high] = value >> 8
                r[low] = value & 0xFF

        case Read("F"):  # POP PSW: the fixed flag bits stay fixed
            def op(dp: Datapath, bus: Bus) -> None:
                value = dp.data = bus.read_memory(dp.address)
                dp.r8["F"] = (value & ~FLAGS_FIXED_ZEROS) | FLAGS_FIXED_ONES

        case Read(dst):
            _check(dst)
            if cycle is BusCycle.IO_READ:
                def op(dp: Datapath, bus: Bus) -> None:
                    dp.r8[dst] = dp.data = bus.read_io(dp.address & 0xFF)
            elif cycle is BusCycle.INT_ACK:
                def op(dp: Datapath, bus: Bus) -> None:
                    dp.r8[dst] = dp.data = bus.acknowledge_interrupt()
            elif cycle in _READ_FROM_MEMORY:
                def op(dp: Datapath, bus: Bus) -> None:
                    dp.r8[dst] = dp.data = bus.read_memory(dp.address)
            else:
                raise ValueError(f"{micro} in a {cycle.value} cycle")

        case Write(src):
            _check(src)
            if cycle is BusCycle.IO_WRITE:
                def op(dp: Datapath, bus: Bus) -> None:
                    value = dp.data = dp.r8[src]
                    bus.write_io(dp.address & 0xFF, value)
            elif cycle in _WRITE_TO_MEMORY:
                def op(dp: Datapath, bus: Bus) -> None:
                    value = dp.data = dp.r8[src]
                    bus.write_memory(dp.address, value)
            else:
                raise ValueError(f"{micro} in a {cycle.value} cycle")

        case Move(dst, src) if dst in PAIRS:
            (dst_high, dst_low), (src_high, src_low) = PAIRS[dst], PAIRS[src]

            def op(dp: Datapath, bus: Bus) -> None:
                r = dp.r8
                r[dst_high] = r[src_high]
                r[dst_low] = r[src_low]

        case Move(dst, src):
            _check(dst)
            _check(src)

            def op(dp: Datapath, bus: Bus) -> None:
                r = dp.r8
                r[dst] = r[src]

        case Swap(x, y):
            (x_high, x_low), (y_high, y_low) = PAIRS[x], PAIRS[y]

            def op(dp: Datapath, bus: Bus) -> None:
                r = dp.r8
                r[x_high], r[x_low], r[y_high], r[y_low] = r[y_high], r[y_low], r[x_high], r[x_low]

        case Alu(alu_op, dst, a, flags):
            function = ALU_FUNCTIONS[alu_op]
            keep = ~flags & 0xFF
            _check(a)
            if dst is None:  # CMP, STC, CMC: only the flags
                def op(dp: Datapath, bus: Bus) -> None:
                    r = dp.r8
                    old = r["F"]
                    r["F"] = (old & keep) | (function(r[a], r["TMP"], old)[1] & flags)
            else:
                _check(dst)

                def op(dp: Datapath, bus: Bus) -> None:
                    r = dp.r8
                    old = r["F"]
                    r[dst], new_flags = function(r[a], r["TMP"], old)
                    r["F"] = (old & keep) | (new_flags & flags)

        case Cond(cc):
            flag, wanted = CONDITION_TESTS[cc]

            def op(dp: Datapath, bus: Bus) -> None:
                dp.cond = bool(dp.r8["F"] & flag) == wanted

        case IfCond(inner):
            inner_op = compile_op(inner, cycle)

            def op(dp: Datapath, bus: Bus) -> None:
                if dp.cond:
                    inner_op(dp, bus)

        case Vector():
            def op(dp: Datapath, bus: Bus) -> None:
                r = dp.r8
                r["W"] = 0
                r["Z"] = r["IR"] & 0x38

        case SetInte(enable):
            def op(dp: Datapath, bus: Bus) -> None:
                dp.inte = enable
                dp.ei_delay = enable

        case Halt():
            def op(dp: Datapath, bus: Bus) -> None:
                dp.halted = True

        case _:
            raise ValueError(f"unknown micro-operation: {micro!r}")
    return op


def _check(name: str) -> None:
    """Catch a misspelt register name when the microcode is compiled, not later."""
    if name not in REGISTERS_8_ALL:
        raise ValueError(f"unknown 8-bit register in the microcode: {name!r}")
