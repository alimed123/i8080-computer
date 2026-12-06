"""The CPU: control unit + datapath, connected to a bus. One tick() is one T-state.

Interrupts, as on the 8080: the INTR input (bus.interrupt_requested) is sampled at the end
of every instruction, and in every T-state while halted. If INTE is set, the interrupt is
accepted: INTE is cleared, the CPU leaves the halt state, and the next instruction starts
with an INTA cycle that reads its opcode (an RST n) from the interrupting device.
EI takes effect only after the instruction that follows it.
"""

from typing import NamedTuple

from .bus import Bus
from .control import ControlUnit
from .datapath import Datapath
from .signals import BusCycle, MicroOp


class Tick(NamedTuple):
    """What happened during one T-state: what you would see on the pins, plus the micro-ops."""

    m: int                       # machine cycle, 1-5 (0 while halted)
    t: int                       # T-state in the cycle, 1-5 (0 while halted)
    bus: BusCycle
    address: int                 # address bus
    strobe: str | None           # MEMR / MEMW / IOR / IOW, if active
    data: int | None             # data bus, if a byte was transferred
    ops: tuple[MicroOp, ...]
    end_of_instruction: bool

    def __str__(self) -> str:
        """One line of the T-state trace: cycle, address bus, strobe, data bus, micro-ops."""
        if self.bus is BusCycle.HALTED:
            return "halted"
        strobe = self.strobe or ""
        data = "" if self.data is None else f"{self.data:02X}"
        ops = "  ".join(str(op) for op in self.ops) or "-"
        return f"M{self.m} T{self.t}  {self.bus.value:<11}  {self.address:04X}  {strobe:<4}  {data:<2}  {ops}"


class CPU:
    def __init__(self, bus: Bus) -> None:
        self.bus = bus
        self.datapath = Datapath()
        self.control = ControlUnit()
        self.cycles = 0  # T-states since reset
        bus.time = lambda: self.cycles  # devices like the timer count the CPU's T-states

    def reset(self) -> None:
        self.datapath.reset()
        self.control.reset()
        self.cycles = 0

    @property
    def halted(self) -> bool:
        """In the halt state (an interrupt can still wake it, if INTE is set)."""
        return self.datapath.halted

    @property
    def stopped(self) -> bool:
        """Halted with interrupts off: nothing but a reset will start it again."""
        return self.datapath.halted and not self.datapath.inte

    def tick(self) -> Tick:
        """Run one T-state, and report what happened in it."""
        dp = self.datapath
        self.cycles += 1
        if dp.halted:
            self._while_halted()
            return Tick(0, 0, BusCycle.HALTED, dp.address, None, None, (), False)
        step = self.control.step(dp.r8["IR"])
        dp.data = None
        bus = self.bus
        for op in step.run:
            op(dp, bus)
        done = self.control.advance(dp.r8["IR"], dp.cond)
        if done and (dp.inte or dp.ei_delay):
            self._end_of_instruction()
        return Tick(step.m, step.t, step.bus, dp.address, step.strobe, dp.data, step.ops, done)

    def step(self) -> bool:
        """Run one T-state, exactly like tick(), but without the report (so faster).

        Returns True at the end of an instruction.
        """
        dp = self.datapath
        self.cycles += 1
        if dp.halted:
            self._while_halted()
            return False
        control, bus, r8 = self.control, self.bus, dp.r8
        for op in control.step(r8["IR"]).run:
            op(dp, bus)
        if control.advance(r8["IR"], dp.cond):
            if dp.inte or dp.ei_delay:  # (skipped entirely while interrupts are off)
                self._end_of_instruction()
            return True
        return False

    def _end_of_instruction(self) -> None:
        """INTR is sampled at the end of every instruction."""
        dp = self.datapath
        if dp.ei_delay:
            dp.ei_delay = False  # this was the EI itself: the next instruction runs first
        elif dp.inte and self.bus.interrupt_requested():
            self._accept_interrupt()

    def _while_halted(self) -> None:
        """While halted, INTR is sampled in every T-state."""
        dp = self.datapath
        if dp.inte and not dp.ei_delay and self.bus.interrupt_requested():
            self._accept_interrupt()

    def _accept_interrupt(self) -> None:
        dp = self.datapath
        dp.inte = False     # no more interrupts until the program says EI again
        dp.halted = False
        self.control.begin_interrupt()

    def step_instruction(self) -> list[Tick]:
        """Run T-states until the current instruction finishes (or the CPU is halted)."""
        ticks = []
        while True:
            tick = self.tick()
            ticks.append(tick)
            if tick.end_of_instruction or tick.bus is BusCycle.HALTED:
                return ticks
