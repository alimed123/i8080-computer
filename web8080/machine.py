"""The 8080 computer, driven by a web page.

The browser demo (web/) runs this very module under Pyodide, in a Web Worker: the same
cpu8080 / asm8080 / fs8080 code as on the PC, not a rewrite. The page sends key presses
and mouse moves; the worker runs the machine in short slices and sends back what the
screen shows (video memory, the text cursor and the mouse pointer) and the registers.

Nothing here needs a browser, so it is tested with pytest like everything else.
"""

import re
import time
from pathlib import Path

from cpu8080.computer import Computer, rom_from_file
from cpu8080.disk import Disk
from cpu8080.interrupts import CLOCK_HZ
from cpu8080.keys import (KEY_DELETE, KEY_DOWN, KEY_END, KEY_HOME, KEY_LEFT, KEY_PAGE_DOWN,
                          KEY_PAGE_UP, KEY_RIGHT, KEY_UP)
from cpu8080.opcodes import disassemble
from cpu8080.screen import COLUMNS, ROWS, SCREEN_END, SCREEN_START, glyph
from fs8080.starter import starter_image

PROJECT = Path(__file__).resolve().parent.parent
BOOT_ROM = PROJECT / "os8080" / "boot.asm"
SHELL = PROJECT / "os8080" / "shell.asm"

# KeyboardEvent.key names -> the 8080 keyboard's codes (cpu8080/keys.py).
BROWSER_KEYS = {
    "ArrowUp": KEY_UP, "ArrowDown": KEY_DOWN, "ArrowLeft": KEY_LEFT, "ArrowRight": KEY_RIGHT,
    "Home": KEY_HOME, "End": KEY_END, "PageUp": KEY_PAGE_UP, "PageDown": KEY_PAGE_DOWN,
    "Delete": KEY_DELETE,
    "Enter": 0x0D, "Backspace": 0x08, "Tab": 0x09, "Escape": 0x1B,
}

CHUNK = 20_000  # T-states run between two looks at the wall clock


def browser_key_code(key: str, ctrl: bool = False) -> int | None:
    """The 8080 key code for a browser KeyboardEvent (its `key` and whether Ctrl was held).
    None for keys the 8080's keyboard does not have (Shift, F1, characters outside ASCII)."""
    if key in BROWSER_KEYS:
        return BROWSER_KEYS[key]
    if len(key) != 1 or ord(key) >= 0x80:
        return None
    if ctrl:
        if key.isalpha() or key in "@[\\]^_":
            return ord(key.upper()) & 0x1F  # Ctrl+S = 13H (EDIT saves), ...
        return None
    return ord(key)


def help_lines(shell: Path = SHELL) -> list[str]:
    """The text the OS prints for HELP, read from the shell's own source (shell.asm)."""
    lines, inside = [], False
    for line in shell.read_text(encoding="latin-1").splitlines():
        if line.startswith("HELP_TEXT:"):
            inside = True
        elif inside and not line.startswith((" ", "\t")):
            break
        if inside:
            lines += re.findall(r"'([^']*)'", line)
    return lines


class WebMachine:
    """One computer: the OS ROM and a disk, run in slices by the page's loop."""

    def __init__(self, rom: bytes | None = None, disk_image: bytes | None = None) -> None:
        self.rom = rom if rom is not None else rom_from_file(BOOT_ROM)
        self.disk_image = disk_image if disk_image is not None else starter_image()
        self.power_on()

    def power_on(self, fresh_disk: bool = False) -> None:
        """Start over: a new machine. The disk keeps what was saved unless fresh_disk."""
        if fresh_disk or not hasattr(self, "disk"):
            self.disk = Disk(sectors=len(self.disk_image) // 256)
            assert self.disk.data is not None
            self.disk.data[:] = self.disk_image
        self.computer = Computer(self.rom, disk=self.disk)
        self.instructions = 0

    def reset(self) -> None:
        """The reset button: the CPU starts again at 0000H; memory and disk are kept."""
        self.computer.reset()

    # --- Running -------------------------------------------------------------------

    def run(self, cycles: int, max_seconds: float = 0.03) -> int:
        """Run up to `cycles` T-states, but stop after about max_seconds of wall time.
        Returns how many T-states ran. Time the CPU spends waiting in HLT passes at once."""
        computer = self.computer
        start = computer.cpu.cycles
        deadline = time.perf_counter() + max_seconds
        while not computer.cpu.stopped:
            left = cycles - (computer.cpu.cycles - start)
            if left <= 0:
                break
            self.instructions += computer.run(max_cycles=min(left, CHUNK)).instructions
            if time.perf_counter() >= deadline:
                break
        computer.console.output.clear()  # the screen shows it all; don't let this grow
        return computer.cpu.cycles - start

    # --- Input ---------------------------------------------------------------------

    def key(self, key: str, ctrl: bool = False) -> bool:
        """A key pressed in the page. True if the 8080's keyboard has it."""
        code = browser_key_code(key, ctrl)
        if code is None:
            return False
        self.computer.console.keys.append(code)
        return True

    def type_text(self, text: str) -> None:
        """Type text as it is ("\\n" is Enter)."""
        for char in text:
            self.key("Enter" if char == "\n" else char)

    def mouse(self, column: int, row: int, buttons: int) -> None:
        """The mouse is over this character cell, with these buttons held (bit 0 left)."""
        mouse = self.computer.bus.screen.mouse
        mouse.move(column, row)
        mouse.set_buttons(buttons & 0x03)

    # --- What the page shows -------------------------------------------------------

    def video(self) -> bytes:
        """Video memory (80 x 25 bytes, bit 7 = inverse), then cursor column and row, mouse
        column and row, and 1 if the screen shows the mouse pointer: 2005 bytes."""
        bus = self.computer.bus
        screen, mouse = bus.screen, bus.screen.mouse
        return bytes(bus.memory[SCREEN_START:SCREEN_END]) + bytes(
            [screen.cursor_column, screen.cursor_row, mouse.column, mouse.row, int(mouse.pointer)])

    def screen_text(self) -> list[str]:
        """The screen as text (inverse video aside), for tests."""
        memory = self.computer.bus.memory
        return ["".join(glyph(memory[SCREEN_START + r * COLUMNS + c]) for c in range(COLUMNS))
                for r in range(ROWS)]

    def state(self) -> dict:
        """Registers and counters for the register panel."""
        cpu = self.computer.cpu
        dp, regs = cpu.datapath, cpu.datapath.regs
        pc = regs.read16("PC")
        text, _ = disassemble(lambda a: self.computer.bus.memory[a & 0xFFFF], pc)
        values = {name: dp.read8(name) for name in ("A", "B", "C", "D", "E", "H", "L")}
        return values | {
            "F": dp.f, "SP": regs.read16("SP"), "PC": pc, "INTE": int(dp.inte),
            "next": text, "halted": cpu.halted, "stopped": cpu.stopped,
            "cycles": cpu.cycles, "instructions": self.instructions,
            "seconds": cpu.cycles / CLOCK_HZ,
        }

    def disk_bytes(self) -> bytes:
        """The disk as it is now (to download as disk.img)."""
        return self.disk.image()


def glyphs() -> list[str]:
    """What the screen shows for codes 00H-7FH (the font ROM)."""
    return [glyph(code) for code in range(0x80)]
