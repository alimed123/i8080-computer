"""The 8080 computer, driven by a web page.

The browser demo (web/) runs this very module under Pyodide, in a Web Worker: the same
cpu8080 / asm8080 / fs8080 code as on the PC, not a rewrite. The page sends key presses
and mouse moves; the worker runs the machine in short slices and sends back what the
screen shows (video memory, the text cursor and the mouse pointer) and the registers.

It is also the debugger's back end: breakpoints, single steps and step over, the code
around PC and a window on memory all come from the real CPU here, not from the page.

Nothing here needs a browser, so it is tested with pytest like everything else.
"""

import json
import re
import time
from pathlib import Path

from asm8080 import assemble_file
from cpu8080 import disasm
from cpu8080.computer import Computer, rom_from_program
from cpu8080.disk import Disk
from cpu8080.interrupts import CLOCK_HZ
from cpu8080.keys import (KEY_DELETE, KEY_DOWN, KEY_END, KEY_HOME, KEY_LEFT, KEY_PAGE_DOWN,
                          KEY_PAGE_UP, KEY_RIGHT, KEY_UP)
from cpu8080.screen import COLUMNS, ROWS, SCREEN_END, SCREEN_START, glyph
from fs8080.starter import PROGRAM_START, starter_files, starter_image, starter_symbols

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
STEP_CYCLES = 4_000_000  # a single step gives up after this long in HLT (2 s of 8080 time)
FLAG_BITS = (("S", 0x80), ("Z", 0x40), ("AC", 0x10), ("P", 0x04), ("CY", 0x01))


REGISTERS_8 = ("A", "B", "C", "D", "E", "H", "L")
REGISTERS_16 = ("SP", "PC")


def parse_hex(text: str | int, digits: int) -> int:
    """A hex number typed in the page: 1F, 1Fh, 0x1F or $1F, at most `digits` digits.
    Raises ValueError (with a message for the page) if it is not one."""
    if isinstance(text, int):
        if not 0 <= text < 16 ** digits:
            raise ValueError(f"{text} does not fit in {digits} hex digits")
        return text
    match = re.fullmatch(r"(?:0x|\$)?([0-9A-Fa-f]+)[Hh]?", text.strip())
    if not match:
        raise ValueError(f"{text.strip()!r} is not a hex number")
    if len(match.group(1).lstrip("0") or "0") > digits:
        raise ValueError(f"{match.group(1).upper()} is more than {digits} hex digits")
    return int(match.group(1), 16)


PREFIX = 24   # how many bytes of a program tell it from the others (its code, not its data)


def starter_programs() -> dict[str, dict]:
    """The programs on the starter disk as the debugger needs to know them:
    {"HI.COM": {"prefix": hex of its first bytes, "labels": {address: name}}}. A program
    that is in memory at 2100H is recognised by those first bytes (the rest of it can
    change as it runs). The entry point is named after the program."""
    files, found = starter_files(), {}
    for name, labels in starter_symbols().items():
        labels = {PROGRAM_START: name.removesuffix(".COM")} | labels  # (a label in the source wins)
        found[name] = {"prefix": files[name][:PREFIX].hex(), "labels": labels}
    return found


def programs_json() -> str:
    """starter_programs() as JSON, for the page (web/build.py writes it to programs.json)."""
    return json.dumps({name: {"prefix": info["prefix"],
                              "labels": {f"{a:04X}": n for a, n in sorted(info["labels"].items())}}
                       for name, info in starter_programs().items()})


def rom_and_labels(path: Path = BOOT_ROM) -> tuple[bytes, dict[int, str]]:
    """The OS ROM, assembled, and the names of its code addresses (for the debugger)."""
    program = assemble_file(path)
    labels = {a: name for a, name in disasm.code_labels(program).items() if a < 0x2000}
    return rom_from_program(program), labels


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

    def __init__(self, rom: bytes | None = None, disk_image: bytes | None = None,
                 labels: dict[int, str] | None = None) -> None:
        self.programs: dict[str, dict] = {}   # name -> {"prefix": hex, "labels": {address: name}}
        if rom is None:
            rom, built = rom_and_labels()
            labels = built if labels is None else labels
            self.programs = starter_programs()
        self.rom = rom
        self.labels: dict[int, str] = labels or {}
        self._recognised: dict[bytes, str | None] = {}
        self.disk_image = disk_image if disk_image is not None else starter_image()
        self.breakpoints: set[int] = set()
        self.power_on()

    def load_labels(self, text: str) -> None:
        """Labels as JSON, {"hex address": "NAME"} (what web/build.py writes)."""
        self.labels = {int(address, 16): name for address, name in json.loads(text).items()}

    def load_programs(self, text: str) -> None:
        """The starter programs' labels as JSON (what programs_json() makes)."""
        self.programs = {name: {"prefix": info["prefix"],
                                "labels": {int(a, 16): n for a, n in info["labels"].items()}}
                         for name, info in json.loads(text).items()}
        self._recognised.clear()

    def program(self) -> str | None:
        """The disk program in memory at 2100H, if it is one we know (by its first
        bytes), as its file name: "LIFE.COM"."""
        head = bytes(self.computer.bus.memory[PROGRAM_START:PROGRAM_START + PREFIX])
        if head not in self._recognised:
            best, best_length = None, 0
            for name, info in self.programs.items():
                prefix = bytes.fromhex(info["prefix"])
                if len(prefix) > best_length and head.startswith(prefix):
                    best, best_length = name, len(prefix)
            self._recognised[head] = best
        return self._recognised[head]

    def current_labels(self) -> dict[int, str]:
        """The labels to show now: the ROM's, and those of the program in memory."""
        name = self.program()
        return self.labels | self.programs[name]["labels"] if name else self.labels

    def power_on(self, fresh_disk: bool = False) -> None:
        """Start over: a new machine. The disk keeps what was saved unless fresh_disk."""
        if fresh_disk or not hasattr(self, "disk"):
            self.disk = Disk(sectors=len(self.disk_image) // 256)
            assert self.disk.data is not None
            self.disk.data[:] = self.disk_image
        self.computer = Computer(self.rom, disk=self.disk)
        self.instructions = 0
        self.hit: int | None = None   # the breakpoint the last run() stopped at...
        self.hit_kind = ""            # ...and why: "breakpoint", or "step over" (back from the call)
        self._over: tuple[int, int] | None = None  # step over: (return address, SP)
        self._out: int | None = None   # step out: the SP when it began
        self._out_prev = 0             # ...and the address of the instruction that ran last
        self._out_hit = False
        self._to: int | None = None    # run to cursor: the address

    def reset(self) -> None:
        """The reset button: the CPU starts again at 0000H; memory and disk are kept."""
        self.computer.reset()
        self.hit = None
        self.cancel()

    # --- Running -------------------------------------------------------------------

    def run(self, cycles: int, max_seconds: float = 0.03) -> int:
        """Run up to `cycles` T-states, but stop after about max_seconds of wall time.
        Returns how many T-states ran. Time the CPU spends waiting in HLT passes at once.

        With breakpoints set (or a step over going on), it stops when PC reaches one, and
        `hit` says which; the instruction there has not run yet. Running again from a
        breakpoint first runs that instruction, so it does not stop at once."""
        computer, cpu = self.computer, self.computer.cpu
        regs = cpu.datapath.regs
        start = cpu.cycles
        deadline = time.perf_counter() + max_seconds
        self.hit = None
        stops = self.breakpoints | ({self._over[0]} if self._over else set())
        if self._to is not None:
            stops = stops | {self._to}
        stop_when = self._out_done if self._out is not None else None
        if stops and regs.read16("PC") in stops and not cpu.stopped:
            self._step_checked(cycles)
            if self._stops_here():
                return cpu.cycles - start
        while not cpu.stopped:
            left = cycles - (cpu.cycles - start)
            if left <= 0:
                break
            result = computer.run(max_cycles=min(left, CHUNK), breakpoints=stops or None,
                                  stop_when=stop_when)
            self.instructions += result.instructions
            if result.breakpoint and not self._stops_here():
                # The return address of a call being stepped over, but reached inside a
                # deeper (recursive) call of it: run on.
                self._step_checked(cycles)
                if self._stops_here():
                    break
            if self.hit is not None or time.perf_counter() >= deadline:
                break
        computer.console.output.clear()  # the screen shows it all; don't let this grow
        return cpu.cycles - start

    # --- Debugging -----------------------------------------------------------------

    def _stops_here(self) -> bool:
        """Is PC at a breakpoint, or back from the call being stepped over? Sets hit."""
        regs = self.computer.cpu.datapath.regs
        pc = regs.read16("PC")
        if pc in self.breakpoints:
            self.hit_kind = "breakpoint"
        elif self._over and pc == self._over[0] and regs.read16("SP") >= self._over[1]:
            self.hit_kind = "step over"
        elif self._to is not None and pc == self._to:
            self.hit_kind = "run to cursor"
        elif self._out_hit:
            self.hit_kind = "step out"
        else:
            return False
        self.cancel()
        self.hit = pc
        return True

    def cancel(self) -> None:
        """Forget a step over, step out or run to cursor that is going on."""
        self._over = self._out = self._to = None
        self._out_hit = False

    def _out_done(self) -> bool:
        """Step out is done when the instruction that just ran was a RET (or Rcc that
        returned) and left SP above where it was when step out began."""
        regs = self.computer.cpu.datapath.regs
        pc, previous = regs.read16("PC"), self._out_prev
        self._out_prev = pc
        if disasm.is_return(self._read, previous) and regs.read16("SP") > (self._out or 0):
            self._out_hit = True
        return self._out_hit

    def _step_checked(self, max_cycles: int) -> None:
        """One instruction inside run(), keeping step out's bookkeeping up to date."""
        self._step(max_cycles)
        if self._out is not None:
            self._out_done()

    def settle(self) -> None:
        """Finish the instruction the CPU is in the middle of (a time slice can end in
        the middle of one), so that PC, the registers and memory are consistent."""
        cpu = self.computer.cpu
        for _ in range(32):
            if cpu.control.index == 0 or cpu.halted:
                return
            if cpu.step():
                self.instructions += 1

    def _step(self, max_cycles: int = STEP_CYCLES) -> int:
        result = self.computer.run(max_cycles=max_cycles, max_instructions=1)
        self.instructions += result.instructions
        return result.instructions

    def step(self) -> int:
        """Run one instruction (if the CPU waits in HLT, until an interrupt wakes it and
        the first instruction of the handler has run). Returns the instructions run."""
        self.hit = None
        self.cancel()
        self.settle()
        ran = self._step()
        self.computer.console.output.clear()
        return ran

    def step_over(self) -> bool:
        """Step, but run a CALL, Ccc or RST through to its return. Returns True when that
        started (the page then lets it run; run() stops at the return address), False when
        it was a plain step."""
        cpu = self.computer.cpu
        regs = cpu.datapath.regs
        read = self._read
        self.settle()
        pc = regs.read16("PC")
        if cpu.halted or not disasm.is_call(read, pc):
            self.step()
            return False
        self.hit = None
        self.cancel()
        self._over = ((pc + disasm.size(read, pc)) & 0xFFFF, regs.read16("SP"))
        return True

    def step_out(self) -> None:
        """Run until the current routine returns: until a RET leaves SP above where it is
        now. (The page then lets it run; run() stops there, and at any breakpoint on the
        way.) From the top level of a program this just runs until a breakpoint."""
        self.settle()
        regs = self.computer.cpu.datapath.regs
        self.hit = None
        self.cancel()
        self._out, self._out_prev = regs.read16("SP"), regs.read16("PC")

    def run_to(self, address: int) -> None:
        """Run until PC reaches `address` (or a breakpoint comes first)."""
        self.settle()
        self.hit = None
        self.cancel()
        self._to = address & 0xFFFF

    # --- Editing -------------------------------------------------------------------

    def set_register(self, name: str, value: str | int) -> int:
        """Change a register (A B C D E H L: 2 hex digits, SP and PC: 4) and return the
        new value. The CPU first finishes the instruction it is in, and a step over or
        run to cursor that was going on is forgotten. Raises ValueError if the name or
        the value is not good, and then changes nothing."""
        name = name.upper()
        if name in REGISTERS_8:
            number = parse_hex(value, 2)
        elif name in REGISTERS_16:
            number = parse_hex(value, 4)
        else:
            raise ValueError(f"{name} is not a register")
        self.settle()
        dp = self.computer.cpu.datapath
        if name in REGISTERS_8:
            dp.write8(name, number)
        else:
            dp.regs.write16(name, number)
            if name == "PC":
                self.cancel()
        return number

    def set_flag(self, name: str, on: bool) -> int:
        """Set or clear one of the flags S Z AC P CY; returns the new F."""
        bits = dict(FLAG_BITS)
        if name.upper() not in bits:
            raise ValueError(f"{name} is not a flag")
        self.settle()
        dp = self.computer.cpu.datapath
        dp.f = (dp.f | bits[name.upper()]) if on else (dp.f & ~bits[name.upper()])
        dp.write8("F", dp.f)  # (keeps the bits that are always 0 or 1 right)
        return dp.f

    def write_memory(self, address: int | str, value: str | int) -> int:
        """Poke one byte into RAM (the ROM, 0000H-1FFFH, ignores writes, as on the real
        board, so that is an error here). Returns the byte as written."""
        where = parse_hex(address, 4)
        number = parse_hex(value, 2)
        bus = self.computer.bus
        if where < bus.rom_size:
            raise ValueError(f"{where:04X}H is in the ROM, which cannot be written")
        self.settle()
        bus.write_memory(where, number)
        return number

    def toggle_breakpoint(self, address: int) -> bool:
        """Set a breakpoint at address, or clear the one there. True if it is now set."""
        address &= 0xFFFF
        if address in self.breakpoints:
            self.breakpoints.discard(address)
            return False
        self.breakpoints.add(address)
        return True

    def set_breakpoint(self, address: int, on: bool = True) -> None:
        if on:
            self.breakpoints.add(address & 0xFFFF)
        else:
            self.breakpoints.discard(address & 0xFFFF)

    def clear_breakpoints(self) -> None:
        self.breakpoints.clear()

    def address_of(self, text: str) -> int | None:
        """An address typed in the page: hex (0043, 43H, 0x43, $43) or a label (PUTS).
        None if it is neither."""
        text = text.strip()
        by_name = {name.upper(): address for address, name in self.current_labels().items()}
        if text.upper() in by_name:
            return by_name[text.upper()]
        digits = re.fullmatch(r"(?:0x|\$)?([0-9A-Fa-f]{1,4})[Hh]?", text)
        return int(digits.group(1), 16) if digits else None

    def _read(self, address: int) -> int:
        return self.computer.bus.memory[address & 0xFFFF]

    def memory(self, start: int, length: int) -> bytes:
        """`length` bytes of memory from `start` (wrapping at FFFFH)."""
        memory = self.computer.bus.memory
        start &= 0xFFFF
        end = start + max(0, min(length, 0x10000))
        if end <= 0x10000:
            return bytes(memory[start:end])
        return bytes(memory[start:]) + bytes(memory[:end - 0x10000])

    def debug(self, memory_start: int = 0, memory_length: int = 256,
              before: int = 7, after: int = 14) -> dict:
        """Everything the debugger panel shows: state(), the flags one by one, the code
        around PC, the top of the stack, the breakpoints and a window on memory."""
        state = self.state()
        read = self._read
        f, sp = state["F"], state["SP"]
        labels = self.current_labels()
        code = disasm.around(read, state["PC"], before, after, labels)
        return state | {
            "flags": {name: int(bool(f & bit)) for name, bit in FLAG_BITS},
            "code": [line.as_dict() for line in code],
            "stack": [read(sp + 2 * i) | read(sp + 2 * i + 1) << 8 for i in range(6)],
            "breakpoints": sorted(self.breakpoints),
            "breakpoint_labels": [labels.get(a) for a in sorted(self.breakpoints)],
            "hit": self.hit,
            "hit_kind": self.hit_kind if self.hit is not None else "",
            "over": self._over is not None or self._out is not None or self._to is not None,
            "label": labels.get(state["PC"]),
            "program": self.program(),
            "memory_start": memory_start & 0xFFFF,
            "memory": self.memory(memory_start, memory_length),
        }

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
        text = disasm.line(self._read, pc, self.current_labels()).text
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
