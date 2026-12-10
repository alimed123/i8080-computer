"""The whole computer: an 8080 CPU, 8 KB of ROM at 0000H, RAM above it, and a console.

    python -m cpu8080.computer os8080/boot.asm    assemble the ROM, power on, and run
    python -m cpu8080.computer rom.bin            the same with a ready-made ROM image

The terminal is the console: what the 8080 prints appears here, and keys you type go
to the 8080 (it shows them itself). Ctrl+C stops the machine.
"""

import argparse
import sys
import time
from collections.abc import Callable, Container
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, TextIO

from .bus import ROM_SIZE, Bus, Console
from .cpu import CPU
from .disk import Disk
from .interrupts import CLOCK_HZ
from .keys import ANSI_KEYS, WINDOWS_KEYS, key_code

if TYPE_CHECKING:
    from asm8080 import Program

@dataclass
class RunResult:
    instructions: int
    cycles: int
    halted: bool  # stopped for good: halted with interrupts off
    breakpoint: bool = False  # stopped by the breakpoints or by stop_when (see Computer.run)


class Computer:
    def __init__(self, rom: bytes = b"", rom_size: int = ROM_SIZE, disk: Disk | None = None) -> None:
        self.bus = Bus(rom_size, disk)
        self.cpu = CPU(self.bus)
        if rom:
            self.load_rom(rom)

    @property
    def console(self) -> Console:
        return self.bus.console

    def load_rom(self, image: bytes) -> None:
        if len(image) > self.bus.rom_size:
            raise ValueError(f"ROM image is {len(image)} bytes; the ROM holds {self.bus.rom_size}")
        self.bus.load(0x0000, image)

    def reset(self) -> None:
        """Like the reset button: the CPU starts again at 0000H. Memory keeps its contents."""
        self.cpu.reset()

    def run(self, max_cycles: int | None = None,
            on_output: Callable[[str], None] | None = None,
            until_idle: bool = False,
            breakpoints: Container[int] | None = None,
            max_instructions: int | None = None,
            stop_when: Callable[[], bool] | None = None) -> RunResult:
        """Run until the CPU stops (HLT with interrupts off), or for max_cycles T-states.
        on_output gets console text as it appears.

        With until_idle, also stop as soon as the program waits for a key that is not there:
        it reads the console status port and finds no key, or it waits in HLT with no key
        and no other interrupt waiting.

        While the CPU waits in HLT for an interrupt, nothing happens on the bus, so the time
        until the next timer tick passes at once instead of T-state by T-state.

        For debuggers: with breakpoints (addresses), stop when an instruction ends with PC
        at one of them, before that instruction runs (the instruction already at PC when
        run() starts does not count). With max_instructions, stop after that many.
        With stop_when, call it after every instruction and stop when it returns True (for
        "step out": it looks at the stack pointer and the instruction that just ran). It
        slows the run down, so it is only for debuggers.
        """
        cpu, console, interrupts = self.cpu, self.console, self.bus.interrupts
        datapath, step = cpu.datapath, cpu.step  # looked up once: this loop runs millions of times
        start = cpu.cycles
        limit = float("inf") if max_cycles is None else start + max_cycles
        printed = len(console.output)
        waits = console.waits
        instructions = 0
        watch = bool(breakpoints) or max_instructions is not None or stop_when is not None
        read_pc = datapath.regs.read16
        while cpu.cycles < limit:
            if datapath.halted:
                if not datapath.inte:
                    break  # stopped for good
                if until_idle and not console.keys and not interrupts.requested():
                    break  # waiting in HLT, with nothing (no key, no click...) to wake it yet
                if not interrupts.requested():
                    wake = interrupts.next_event()
                    if wake >= limit:  # nothing wakes it during this run: the time just passes
                        if limit == float("inf"):
                            break
                        cpu.cycles = int(limit)
                        break
                    # Jump to just before the timer's tick; the next step() then samples INTR
                    # in exactly the T-state it would have, ticking one T-state at a time.
                    cpu.cycles = int(wake) - 1
            if step():
                instructions += 1
                if on_output and len(console.output) > printed:
                    on_output(console.output[printed:].decode("latin-1"))
                    printed = len(console.output)
                if until_idle and console.waits != waits:
                    break
                if watch:
                    if breakpoints and read_pc("PC") in breakpoints:
                        return RunResult(instructions, cpu.cycles - start, cpu.stopped, True)
                    if stop_when is not None and stop_when():
                        return RunResult(instructions, cpu.cycles - start, cpu.stopped, True)
                    if max_instructions is not None and instructions >= max_instructions:
                        break
        return RunResult(instructions, cpu.cycles - start, cpu.stopped)


def raw_stdout() -> None:
    """Let the 8080's own line ends (CR LF) through as they are. Otherwise Python on
    Windows turns each LF into CR LF, and saved or piped output gets CR CR LF."""
    try:
        sys.stdout.reconfigure(newline="")  # type: ignore[union-attr]
    except AttributeError:
        pass


def rom_from_source(source: str) -> bytes:
    """Assemble a ROM. It must start at 0000H and fit in the ROM."""
    from asm8080 import assemble
    return rom_from_program(assemble(source))


def rom_from_file(path: Path) -> bytes:
    """Assemble a ROM from a source file (and the files it includes)."""
    from asm8080 import assemble_file
    return rom_from_program(assemble_file(path))


def rom_from_program(program: "Program") -> bytes:
    """The ROM image of an assembled program. It must start at 0000H and fit in the ROM."""
    start, image = program.image()
    if start != 0x0000:
        raise ValueError(f"a ROM must start at 0000H (ORG 0), not {start:04X}H")
    if len(image) > ROM_SIZE:
        raise ValueError(f"the ROM is 0000H-{ROM_SIZE - 1:04X}H; this program goes up to "
                         f"{len(image) - 1:04X}H")
    return image


class Keyboard:
    """Keys from the terminal, one at a time, as the 8080's keyboard codes (cpu8080/keys.py).

    In a terminal the keys are read without the terminal echoing them: the 8080 program
    decides what to show. The arrow keys and the like arrive as several codes (from a
    Windows console) or as an escape sequence (from other terminals); each becomes its
    one keyboard code. Piped input is read one character at a time, as it is.
    """

    END_KEYS = ("\x04", "\x1a")  # Ctrl+D, Ctrl+Z: end of input
    ESCAPE_WAIT = 0.03           # seconds: Esc followed this soon by more is a sequence

    def __init__(self, stream: TextIO | None = None) -> None:
        self.stream = stream or sys.stdin
        self.interactive = self.stream.isatty()

    def read(self) -> int | None:
        """The next key's code, or None at the end of the input. Ctrl+C raises KeyboardInterrupt.
        Keys the 8080's keyboard does not have (F1, characters outside ASCII) are skipped."""
        while True:
            if self.interactive and sys.platform == "win32":
                code = self._read_windows()
            elif self.interactive:
                code = self._read_terminal()
            else:
                code = self._code(self.stream.read(1))
            if code != -1:
                return code

    def _code(self, char: str) -> int | None:
        """A character's code: None at the end of the input, -1 to skip it."""
        if char == "\x03":
            raise KeyboardInterrupt
        if not char or char in self.END_KEYS:
            return None
        code = key_code(char)
        return -1 if code is None else code

    def _read_windows(self) -> int | None:
        import msvcrt
        char = msvcrt.getwch()
        if char in ("\x00", "\xe0"):  # the arrow keys and others come as two codes
            return WINDOWS_KEYS.get(msvcrt.getwch(), -1)
        return self._code(char)

    def _read_terminal(self) -> int | None:
        import os
        import select
        import termios
        import tty
        fd = self.stream.fileno()
        saved = termios.tcgetattr(fd)
        try:
            tty.setcbreak(fd, termios.TCSADRAIN)  # not TCSAFLUSH: that would throw away typed-ahead keys
            # Read the file descriptor itself: the stream's buffer would hide from select()
            # the rest of an escape sequence.
            char = os.read(fd, 1).decode("latin-1")
            if char != "\x1b" or not select.select([fd], [], [], self.ESCAPE_WAIT)[0]:
                return self._code(char)
            sequence = os.read(fd, 1).decode("latin-1")
            if sequence not in "[O":
                return -1                 # Alt with a key: not on the 8080's keyboard
            while not (sequence[-1].isalpha() or sequence[-1] == "~") or len(sequence) == 1:
                sequence += os.read(fd, 1).decode("latin-1")
            return escape_code(sequence[1:])
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, saved)


def escape_code(sequence: str) -> int:
    """The keyboard code for a terminal's escape sequence (what comes after ESC [ or ESC O),
    or -1 for one the 8080's keyboard has no key for. "1;5A" (Ctrl+Up) counts as "A"."""
    if sequence in ANSI_KEYS:
        return ANSI_KEYS[sequence]
    if ";" in sequence:
        return escape_code(sequence.split(";")[0] + "~" if sequence.endswith("~")
                           else sequence[-1])
    return -1


def main(argv: list[str] | None = None, stdin: TextIO | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m cpu8080.computer", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    from asm8080 import AssemblyError
    from fs8080.starter import DEFAULT_DISK, ensure_disk

    parser.add_argument("rom", type=Path, help="ROM source (.asm) or image (.bin)")
    parser.add_argument("--disk", type=Path, default=DEFAULT_DISK,
                        help="disk image (default: disk.img in the project; made if it is not there)")
    parser.add_argument("--no-disk", action="store_true", help="run without a disk")
    parser.add_argument("--max-cycles", type=int, default=None, help="stop after this many T-states")
    args = parser.parse_args(argv)

    try:
        if args.rom.suffix.lower() == ".asm":
            rom = rom_from_file(args.rom)
        else:
            rom = args.rom.read_bytes()
        disk = None
        if not args.no_disk:
            if ensure_disk(args.disk):
                print(f"[made a new disk: {args.disk}]")
            disk = Disk.open(args.disk)
        computer = Computer(rom, disk=disk)
    except AssemblyError as error:
        print(f"{args.rom}: {len(error.errors)} error(s)\n" + "\n".join(error.errors), file=sys.stderr)
        return 1
    except (OSError, ValueError) as error:
        print(f"{error}", file=sys.stderr)
        return 1

    raw_stdout()
    disk_text = "no disk" if disk is None else f"disk {args.disk}"
    print(f"[power on: {args.rom}, {len(rom)} bytes of ROM, {disk_text}. Ctrl+C stops.]")
    def echo(text: str) -> None:
        sys.stdout.write(text)
        sys.stdout.flush()
    keyboard = Keyboard(stdin)
    instructions = cycles = 0
    state = "stopped (cycle limit)"
    try:
        while args.max_cycles is None or cycles < args.max_cycles:
            budget = None if args.max_cycles is None else args.max_cycles - cycles
            result = computer.run(budget, on_output=echo, until_idle=True)
            instructions += result.instructions
            cycles += result.cycles
            if result.halted:
                state = "halted"
                break
            if computer.console.keys or (budget is not None and result.cycles >= budget):
                continue
            waiting_since = time.perf_counter()
            key = keyboard.read()  # the program is waiting for a key
            if key is None:
                state = "stopped (end of input)"
                break
            if computer.cpu.halted:
                # The 8080 waited in HLT while we waited for the key: let that time pass for
                # it too (timer interrupts and all), so its clock keeps up with real time.
                waited = int((time.perf_counter() - waiting_since) * CLOCK_HZ)
                if budget is not None:
                    waited = min(waited, budget - result.cycles)
                result = computer.run(waited, on_output=echo)
                instructions += result.instructions
                cycles += result.cycles
            computer.console.keys.append(key)
    except KeyboardInterrupt:
        state = "stopped with Ctrl+C"
    milliseconds = cycles / CLOCK_HZ * 1000
    print(f"\n[{state} after {instructions:,} instructions, {cycles:,} T-states "
          f"= {milliseconds:.1f} ms on a 2 MHz 8080]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
