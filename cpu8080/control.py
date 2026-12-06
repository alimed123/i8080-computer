"""The control unit: a sequencer that walks through the microcode.

Each opcode's microcode (microcode.py) is laid out once, when the program starts, as
a flat list of steps, one per T-state, with its micro-operations already compiled
(datapath.compile_op) and its bus strobe already worked out. The control unit's
whole state is then one number: which step comes next. In VHDL this is the
microcode ROM plus a small state machine.

The first three steps of every opcode are the same (the opcode fetch), because the
CPU does not know the opcode until the end of T3. After an interrupt has been
accepted, an instruction's first three steps are the INTA fetch instead
(INTA_SCHEDULES).
"""

import dataclasses
from dataclasses import dataclass

from .datapath import Op, compile_op
from .microcode import INTA_CYCLE, PROGRAMS, Program
from .signals import BusCycle, MachineCycle, MicroOp


@dataclass(frozen=True, slots=True)
class Step:
    """One T-state of an instruction."""

    m: int                      # machine cycle, 1-5
    t: int                      # T-state in the cycle, 1-5
    bus: BusCycle
    ops: tuple[MicroOp, ...]    # the micro-operations, as written in the microcode
    run: tuple[Op, ...]         # the same, compiled
    strobe: str | None          # MEMR / MEMW / IOR / IOW, if active in this T-state
    gate: bool                  # first T-state of a cycle that runs only if the condition is true


def _steps(m: int, cycle: MachineCycle) -> list[Step]:
    return [Step(m, t, cycle.bus, ops, tuple(compile_op(op, cycle.bus) for op in ops),
                 cycle.bus.strobe_at(t), cycle.only_if_cond and t == 1)
            for t, ops in enumerate(cycle.states, start=1)]


def schedule(program: Program) -> tuple[Step, ...]:
    return tuple(step for m, cycle in enumerate(program, start=1) for step in _steps(m, cycle))


SCHEDULES: tuple[tuple[Step, ...], ...] = tuple(schedule(program) for program in PROGRAMS)
"""The steps of every opcode, indexed by opcode."""

INTA_STEPS = tuple(_steps(1, INTA_CYCLE))


def _inta_schedule(steps: tuple[Step, ...]) -> tuple[Step, ...]:
    # The whole of M1 is an INTA cycle (the status is held for the machine cycle), so its
    # T4 and T5 are INTA steps too. They have no Read or Write, so their code is the same.
    rest = tuple(dataclasses.replace(s, bus=BusCycle.INT_ACK) if s.m == 1 else s for s in steps[3:])
    return INTA_STEPS + rest


INTA_SCHEDULES: tuple[tuple[Step, ...], ...] = tuple(_inta_schedule(steps) for steps in SCHEDULES)
"""The same, for an instruction supplied by an interrupting device (its M1 is an INTA cycle)."""


class ControlUnit:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.index = 0             # the next step of the current instruction (0 = M1 T1)
        self.ir = 0                # the opcode whose steps are being followed
        self.table = SCHEDULES     # INTA_SCHEDULES for an instruction started by an interrupt

    @property
    def m(self) -> int:
        """The machine cycle of the next T-state, 0-based (0 = M1)."""
        return self.table[self.ir][self.index].m - 1

    @property
    def t(self) -> int:
        """The next T-state within its machine cycle, 0-based (0 = T1)."""
        return self.table[self.ir][self.index].t - 1

    @property
    def acknowledging(self) -> bool:
        """True from the moment an interrupt is accepted until its instruction has finished."""
        return self.table is INTA_SCHEDULES

    def begin_interrupt(self) -> None:
        """The next instruction starts with an INTA cycle instead of a normal fetch."""
        self.index = 0
        self.table = INTA_SCHEDULES

    def step(self, ir: int) -> Step:
        """The step to run now. (During the fetch, IR still holds the previous opcode;
        that is fine, because the fetch steps are the same for every opcode.)"""
        return self.table[ir][self.index]

    def advance(self, ir: int, cond: bool) -> bool:
        """Move to the next step. Returns True when the instruction has finished.

        `cond` is the condition latch: when it is false, the instruction ends before the
        first step of a cycle that only runs if the condition is true.
        """
        self.ir = ir
        steps = self.table[ir]
        index = self.index + 1
        if index == len(steps) or (not cond and steps[index].gate):
            self.index = 0
            self.table = SCHEDULES
            return True
        self.index = index
        return False
