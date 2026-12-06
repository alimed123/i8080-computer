"""The interrupt controller and the timer.

    port 08H  OUT/IN  mask: which sources may interrupt (bit 0 timer, bit 1 keyboard, bit 2 mouse)
    port 09H  IN      pending: which sources want attention (whatever the mask)
              OUT     clear: each 1 bit clears that source's request (the timer's, the mouse's)
    port 0AH  OUT/IN  timer period in milliseconds, 1-255; 0 stops the timer

    source     wants attention                          vector
    timer      once every period (until taken)          RST 1  (0008H)
    keyboard   while a key is waiting                   RST 2  (0010H)
    mouse      a button was pressed or let go (until    RST 3  (0018H)
               taken)

The CPU's INTR input is "some source that is not masked wants attention". When the CPU
accepts an interrupt, it runs an interrupt acknowledge (INTA) cycle and reads the
instruction to run from the data bus: the controller supplies RST n for the source with
the highest priority (in the order above), and clears that source's request (the timer's
or the mouse's; the keyboard's goes away when the key is read).

The timer counts the CPU's T-states (2,000 per millisecond at 2 MHz), not the PC's clock,
so a program sees the same timing every time it runs.
"""

from collections.abc import Callable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .screen import Mouse

CLOCK_HZ = 2_000_000                 # a standard 8080 runs at 2 MHz
T_STATES_PER_MS = CLOCK_HZ // 1000

INTERRUPT_MASK = 0x08
INTERRUPT_PENDING = 0x09
TIMER_PERIOD = 0x0A
INTERRUPT_PORTS = range(INTERRUPT_MASK, TIMER_PERIOD + 1)

SOURCE_TIMER = 0x01
SOURCE_KEYBOARD = 0x02
SOURCE_MOUSE = 0x04
SOURCES = SOURCE_TIMER | SOURCE_KEYBOARD | SOURCE_MOUSE
RST_1 = 0xCF  # the opcode of RST 1: the timer's vector, 0008H
RST_2 = 0xD7  # the opcode of RST 2: the keyboard's vector, 0010H
RST_3 = 0xDF  # the opcode of RST 3: the mouse's vector, 0018H
RST_7 = 0xFF  # what an INTA cycle reads if nothing answers (the bus floats high)


class Timer:
    def __init__(self) -> None:
        self.milliseconds = 0  # the period; 0 = stopped
        self.deadline = 0      # the T-state of the next tick
        self.pending = False

    def start(self, milliseconds: int, now: int) -> None:
        self.milliseconds = milliseconds
        self.pending = False
        self.deadline = now + milliseconds * T_STATES_PER_MS

    def update(self, now: int) -> None:
        """Catch up to T-state `now`. Ticks that come while one is still pending are lost,
        as on real hardware (there is only one request flip-flop)."""
        if self.milliseconds and now >= self.deadline:
            self.pending = True
            period = self.milliseconds * T_STATES_PER_MS
            self.deadline += ((now - self.deadline) // period + 1) * period

    def next_tick(self) -> float:
        """The T-state of the next tick, or infinity if the timer is stopped."""
        return self.deadline if self.milliseconds else float("inf")


class InterruptController:
    def __init__(self, keys_waiting: Callable[[], bool], mouse: "Mouse",
                 now: Callable[[], int]) -> None:
        self.keys_waiting = keys_waiting
        self.mouse = mouse
        self.now = now        # the CPU's T-state counter
        self.mask = 0
        self.timer = Timer()

    def pending(self) -> int:
        self.timer.update(self.now())
        return ((SOURCE_TIMER if self.timer.pending else 0)
                | (SOURCE_KEYBOARD if self.keys_waiting() else 0)
                | (SOURCE_MOUSE if self.mouse.pending else 0))

    def requested(self) -> bool:
        """The INTR line."""
        return bool(self.pending() & self.mask)

    def acknowledge(self) -> int:
        """An INTA cycle: the opcode to run (RST n), for the source with the highest priority."""
        sources = self.pending() & self.mask
        if sources & SOURCE_TIMER:
            self.timer.pending = False
            return RST_1
        if sources & SOURCE_KEYBOARD:
            return RST_2
        if sources & SOURCE_MOUSE:
            self.mouse.pending = False
            return RST_3
        return RST_7

    def next_event(self) -> float:
        """The T-state at which the timer will next want attention (if it may interrupt)."""
        return self.timer.next_tick() if self.mask & SOURCE_TIMER else float("inf")

    def read(self, port: int) -> int:
        if port == INTERRUPT_MASK:
            return self.mask
        if port == INTERRUPT_PENDING:
            return self.pending()
        return self.timer.milliseconds  # TIMER_PERIOD

    def write(self, port: int, value: int) -> None:
        if port == INTERRUPT_MASK:
            self.mask = value & SOURCES
        elif port == INTERRUPT_PENDING:
            self.timer.update(self.now())  # first the ticks up to now, then clear them
            if value & SOURCE_TIMER:
                self.timer.pending = False
            if value & SOURCE_MOUSE:
                self.mouse.pending = False
        else:  # TIMER_PERIOD
            self.timer.start(value, self.now())
