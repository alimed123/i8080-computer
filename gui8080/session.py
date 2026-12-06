"""What the GUI shows, without any window code, so it can be tested on its own.

A Session holds one Computer, the file its ROM came from, the source listing, the
most recent T-states, and what the last action (a step or a run) changed, so the
window can highlight it.
"""

from collections import deque
from pathlib import Path

from asm8080 import Program, assemble_file, listing_lines
from cpu8080.computer import Computer, rom_from_program
from cpu8080.cpu import Tick
from cpu8080.disk import Disk
from cpu8080.interrupts import CLOCK_HZ
from cpu8080.explain import explain
from cpu8080.opcodes import disassemble
from cpu8080.signals import BusCycle

HISTORY = 200  # T-states kept for the bus view

# Speed choices for Run, in T-states per second (None: as fast as possible).
SPEEDS: dict[str, int | None] = {
    "1 T-state/s": 1,
    "10 T-states/s": 10,
    "100 T-states/s": 100,
    "1,000 T-states/s": 1_000,
    "10,000 T-states/s": 10_000,
    "100,000 T-states/s": 100_000,
    "as fast as possible": None,
}

VISIBLE_REGISTERS = ("A", "B", "C", "D", "E", "H", "L", "F", "SP", "PC")
INTERNAL_REGISTERS = ("IR", "TMP", "W", "Z", "INTE")
_WRITES = (BusCycle.MEM_WRITE, BusCycle.STACK_WRITE)


class Session:
    def __init__(self, disk: Disk | None = None) -> None:
        self.disk = disk  # stays in the machine when another ROM is loaded
        self.computer = Computer(disk=disk)
        self.path: Path | None = None
        self.program: Program | None = None
        self.listing: list[tuple[int | None, str]] = []
        self.line_of_address: dict[int, int] = {}
        self._clear()

    # --- Loading ---------------------------------------------------------------------

    def load(self, path: Path) -> None:
        """Load a ROM from an .asm source (assembled here) or a .bin image.

        Raises AssemblyError or ValueError; the current machine is kept if loading fails.
        """
        if path.suffix.lower() == ".asm":
            program = assemble_file(path)
            computer = Computer(rom_from_program(program), disk=self.disk)
        else:
            program = None
            computer = Computer(path.read_bytes(), disk=self.disk)
        self.computer, self.path, self.program = computer, path, program
        self.listing = listing_lines(program) if program else []
        self.line_of_address = {address: i for i, (address, _) in enumerate(self.listing)
                                if address is not None}
        self._clear()

    def reload(self) -> None:
        """Load the same file again, for example after editing it."""
        if self.path:
            self.load(self.path)

    def reset(self) -> None:
        """The reset button: the CPU starts again at 0000H. Memory keeps its contents;
        the console screen is cleared."""
        self.computer.reset()
        self.computer.console.output.clear()
        self._clear()

    def _clear(self) -> None:
        self._lines: list[str] = [""]   # the console screen, built up as output arrives
        self._column = 0                # where the cursor is on the last line
        self._screen_from = 0           # how many output bytes are already on it
        self.history: deque[Tick] = deque(maxlen=HISTORY)
        self.instructions = 0
        self.previous = self.registers()  # register values before the last action
        self.changed: set[str] = set()     # registers the last action changed
        self.written: set[int] = set()     # memory addresses the last action wrote
        self._instruction_start = self.computer.cpu.datapath.regs.read16("PC")

    # --- Running ---------------------------------------------------------------------

    @property
    def halted(self) -> bool:
        """In the halt state: stopped, or waiting for an interrupt."""
        return self.computer.cpu.halted

    @property
    def stopped(self) -> bool:
        """Halted with interrupts off: nothing more will happen until Reset."""
        return self.computer.cpu.stopped

    def step_tick(self) -> None:
        """Run one T-state."""
        self._action(lambda: self._tick())

    def step_instruction(self, max_wait: int = 2_000_000) -> None:
        """Run T-states until the current instruction finishes. While the CPU waits in HLT,
        that means until an interrupt wakes it and its first instruction is done (but at
        most max_wait T-states, in case nothing ever comes)."""
        def until_end() -> None:
            for _ in range(max_wait):
                if self.stopped or self._tick().end_of_instruction:
                    return
        self._action(until_end)

    def run(self, max_ticks: int) -> int:
        """Run up to max_ticks T-states (fewer if the CPU stops). Returns how many ran."""
        count = 0
        def ticks() -> None:
            nonlocal count
            while count < max_ticks and not self.stopped:
                self._tick()
                count += 1
        self._action(ticks)
        return count

    def _action(self, work) -> None:
        if self.stopped:
            return
        self.previous = self.registers()
        self.written = set()
        work()
        after = self.registers()
        self.changed = {name for name, value in after.items() if value != self.previous[name]}

    def _tick(self) -> Tick:
        cpu = self.computer.cpu
        if cpu.control.m == 0 and cpu.control.t == 0:
            self._instruction_start = cpu.datapath.regs.read16("PC")
        tick = cpu.tick()
        self.history.append(tick)
        if tick.end_of_instruction:
            self.instructions += 1
        if tick.bus in _WRITES and tick.data is not None:
            self.written.add(tick.address)
        return tick

    # --- What to show ----------------------------------------------------------------

    def registers(self) -> dict[str, int]:
        dp = self.computer.cpu.datapath
        regs = dp.regs
        values = {name: dp.read8(name) for name in ("A", "B", "C", "D", "E", "H", "L")}
        values |= {"F": dp.f, "SP": regs.read16("SP"), "PC": regs.read16("PC"),
                   "IR": dp.ir, "TMP": dp.tmp, "W": regs.read8("W"), "Z": regs.read8("Z"),
                   "INTE": int(dp.inte)}
        return values

    @property
    def at_instruction_start(self) -> bool:
        control = self.computer.cpu.control
        return control.m == 0 and control.t == 0

    def next_state(self) -> str:
        """The T-state the next tick will run, e.g. "M2 T1"."""
        if self.stopped:
            return "halted"
        if self.halted:
            return "waiting (HLT)"
        control = self.computer.cpu.control
        return f"M{control.m + 1} T{control.t + 1}"

    def current_address(self) -> int:
        """The instruction about to run, the one in progress if we are inside it,
        or the HLT if the CPU has halted."""
        if self.at_instruction_start and not self.halted:
            return self.computer.cpu.datapath.regs.read16("PC")
        return self._instruction_start

    @property
    def interrupting(self) -> bool:
        """True while the CPU runs an instruction supplied by an interrupt (an RST)."""
        return self.computer.cpu.control.acknowledging

    def current_instruction(self) -> tuple[int, str, str]:
        """(address, instruction, what it does). During an interrupt the instruction is the
        RST the interrupting device supplies, not what is in memory at the address."""
        address = self.current_address()
        if self.interrupting:
            if self.computer.cpu.control.index < 3:  # the INTA cycle has not read it yet
                return address, "(interrupt)", "the INTA cycle is reading the instruction to run"
            opcode = self.computer.cpu.datapath.ir
            supplied = (lambda _: opcode)  # noqa: E731 - a one-byte "memory" holding the RST
            return address, disassemble(supplied, 0)[0], explain(supplied, 0)
        read = self.computer.bus.memory.__getitem__
        text, _ = disassemble(read, address)
        return address, text, explain(read, address)

    def disassembly(self, start: int, count: int) -> list[tuple[int, str]]:
        """(address, line) for `count` instructions from `start`; for code with no listing."""
        read = self.computer.bus.memory.__getitem__
        lines = []
        address = start
        for _ in range(count):
            text, size = disassemble(read, address)
            raw = " ".join(f"{read((address + i) & 0xFFFF):02X}" for i in range(size))
            lines.append((address, f"{address:04X}  {raw:<10}  {text}"))
            address = (address + size) & 0xFFFF
        return lines

    def hex_dump(self, start: int, rows: int) -> list[str]:
        """16 bytes per row: address, hex bytes, and the printable characters."""
        memory = self.computer.bus.memory
        lines = []
        for row in range(rows):
            address = (start + 16 * row) & 0xFFFF
            data = [memory[(address + i) & 0xFFFF] for i in range(16)]
            text = "".join(chr(b) if 0x20 <= b < 0x7F else "." for b in data)
            lines.append(f"{address:04X}  {' '.join(f'{b:02X}' for b in data)}  {text}")
        return lines

    def console_text(self) -> str:
        """The console screen: what the 8080 printed, as a simple terminal shows it.

        LF starts a new line; CR moves back to the start of the line and BS one place
        left, and what is printed next replaces what was there.
        """
        output = self.computer.console.output
        if len(output) < self._screen_from:  # the output was cleared
            self._lines, self._column, self._screen_from = [""], 0, 0
        lines = self._lines
        for char in output[self._screen_from:].decode("latin-1"):
            if char == "\n":
                lines.append("")
                self._column = 0
            elif char == "\r":
                self._column = 0
            elif char == "\b":
                self._column = max(self._column - 1, 0)
            else:
                line = lines[-1]
                lines[-1] = line[:self._column] + char + line[self._column + 1:]
                self._column += 1
        self._screen_from = len(output)
        return "\n".join(lines)

    def send_key(self, char: str) -> None:
        """A character typed on the keyboard (the OS reads it from port 01H)."""
        self.press_key(ord(char) & 0xFF)

    def press_key(self, code: int) -> None:
        """A key pressed on the keyboard, as its code (see cpu8080/keys.py)."""
        self.computer.console.keys.append(code)

    def status(self) -> str:
        cycles = self.computer.cpu.cycles
        if self.stopped:
            state = "HALTED"
        elif self.halted:
            state = "WAITING for an interrupt (HLT)"
        else:
            state = f"next {self.next_state()}"
        milliseconds = cycles / CLOCK_HZ * 1000
        disk = self.disk.path.name if self.disk and self.disk.path else "in memory" if self.disk else "none"
        return (f"{state}   |   {self.instructions:,} instructions   |   {cycles:,} T-states "
                f"= {milliseconds:,.3f} ms on a 2 MHz 8080   |   disk: {disk}")
