"""The 8080 computer in a window.

    +--------------------------+-------------------------------------------+
    | Registers / Flags /      | Program: the source listing, with the     |
    | Inside the CPU           | instruction about to run highlighted      |
    +--------------------------+-------------------------------------------+
    | Console (OS output;      | Bus: one line per T-state                 |
    | click and type for keys) |                                           |
    +--------------------------+-------------------------------------------+
    | Memory (hex)                                                          |
    +-----------------------------------------------------------------------+

Values the last step changed are highlighted in yellow.
Keys: F5 run/pause, F10 step instruction, F11 step T-state, Ctrl+R reload, Ctrl+O open.
"""

import time
import tkinter as tk
from pathlib import Path
from typing import Literal
from tkinter import filedialog, messagebox, ttk
from tkinter import font as tkfont

from asm8080 import AssemblyError
from cpu8080.alu import FLAG_AC, FLAG_CY, FLAG_P, FLAG_S, FLAG_Z
from cpu8080.disk import Disk
from cpu8080.keys import key_code
from cpu8080.opcodes import OPCODES

from .screen_window import ScreenWindow
from .session import SPEEDS, Session

DEFAULT_ROM = Path(__file__).resolve().parent.parent / "os8080" / "boot.asm"
DEFAULT_SPEED = "as fast as possible"
FRAME_MS = 30           # how often the screen updates while running
FRAME_BUDGET = 0.020    # seconds of simulation per frame at full speed
CHANGED = "#ffe27a"     # a value the last step changed
CURRENT = "#cfe3ff"     # the current instruction / newest T-state
PLAIN = "white"
BUS_LINES = 14
MEMORY_ROWS = 8
FLAGS = (("S", FLAG_S), ("Z", FLAG_Z), ("AC", FLAG_AC), ("P", FLAG_P), ("CY", FLAG_CY))


class App:
    def __init__(self, root: tk.Tk | tk.Toplevel, path: Path | None = None,
                 disk: Disk | None = None, with_screen: bool = True) -> None:
        self.root = root
        self.session = Session(disk)
        self.running = False
        self.after_id: str | None = None
        self.credit = 0.0      # T-states owed at the chosen speed
        self.last_frame = 0.0
        self.chunk = 2_000     # T-states per frame at full speed (adapts to this PC)
        self.memory_start = 0x0000
        self.shown_console = ""  # what the console panel shows now
        self.program_mode: str | None = None  # "listing" or "disassembly"
        self.fixed = _fixed_font(root)
        self._build()
        self._bind_keys()
        self.screen: ScreenWindow | None = None
        if with_screen:
            self.screen = ScreenWindow(root, self.session, self.fixed, {
                "<F5>": self.toggle_run, "<F10>": self.step_instruction, "<F11>": self.step_tick})
        if path:
            self.open_file(path)
        self.refresh()

    # --- Layout ------------------------------------------------------------------------

    def _build(self) -> None:
        root = self.root
        root.title("8080 computer")
        root.columnconfigure(1, weight=1)
        root.rowconfigure(1, weight=3)
        root.rowconfigure(2, weight=2)
        root.protocol("WM_DELETE_WINDOW", self.close)

        bar = ttk.Frame(root, padding=4)
        bar.grid(row=0, column=0, columnspan=2, sticky="ew")
        for text, command in (("Open...", self.ask_open), ("Reload", self.reload),
                              ("Reset", self.reset), ("Step T-state", self.step_tick),
                              ("Step instruction", self.step_instruction)):
            ttk.Button(bar, text=text, command=command).pack(side="left", padx=2)
        self.run_button = ttk.Button(bar, text="Run", width=8, command=self.toggle_run)
        self.run_button.pack(side="left", padx=2)
        ttk.Button(bar, text="Screen", command=self.show_screen).pack(side="left", padx=2)
        ttk.Label(bar, text="Speed:").pack(side="left", padx=(14, 2))
        self.speed = tk.StringVar(value=DEFAULT_SPEED)
        ttk.Combobox(bar, textvariable=self.speed, values=list(SPEEDS), state="readonly",
                     width=20).pack(side="left")

        self._build_cpu_panel(ttk.Frame(root, padding=4))

        program = ttk.LabelFrame(root, text="Program", padding=4)
        program.grid(row=1, column=1, sticky="nsew", padx=4, pady=2)
        self.instruction_label = ttk.Label(program, font=self.fixed, anchor="w")
        self.instruction_label.pack(side="bottom", fill="x", pady=(4, 0))
        self.program_text = self._text(program, height=16, width=72)

        console = ttk.LabelFrame(root, text="Console  (click here and type to send keys)", padding=4)
        console.grid(row=2, column=0, sticky="nsew", padx=4, pady=2)
        self.console_text = self._text(console, height=BUS_LINES, width=56, wrap="char")
        self.console_text.configure(state="normal", background="#101418", foreground="#d8f8d8",
                                    insertbackground="#d8f8d8")
        self.console_text.bind("<Key>", self._console_key)

        bus = ttk.LabelFrame(root, text="Bus: one line per T-state (cycle, kind, address, strobe, "
                                        "data, micro-operations)", padding=4)
        bus.grid(row=2, column=1, sticky="nsew", padx=4, pady=2)
        self.bus_text = self._text(bus, height=BUS_LINES, width=72)

        self._build_memory_panel()

        self.status = ttk.Label(root, anchor="w", relief="sunken", padding=(6, 2))
        self.status.grid(row=4, column=0, columnspan=2, sticky="ew")
        ttk.Label(root, padding=(6, 0, 6, 4), foreground="#666",
                  text="F5 run/pause   F10 step instruction   F11 step T-state   "
                       "Ctrl+R reload   Ctrl+O open   (yellow = changed by the last step)"
                  ).grid(row=5, column=0, columnspan=2, sticky="w")

    def _build_cpu_panel(self, frame: ttk.Frame) -> None:
        frame.grid(row=1, column=0, sticky="nsew")
        self.value_labels: dict[str, tk.Label] = {}

        regs = ttk.LabelFrame(frame, text="Registers", padding=6)
        regs.pack(fill="x")
        for row, pair in enumerate((("A", "F"), ("B", "C"), ("D", "E"), ("H", "L"), ("SP", "PC"))):
            for col, name in enumerate(pair):
                ttk.Label(regs, text=name).grid(row=row, column=2 * col, sticky="e",
                                                padx=(16 if col else 0, 4))
                self.value_labels[name] = self._value_label(regs, 6)
                self.value_labels[name].grid(row=row, column=2 * col + 1, sticky="w", pady=1)

        flags = ttk.LabelFrame(frame, text="Flags", padding=6)
        flags.pack(fill="x", pady=(6, 0))
        self.flag_labels: dict[str, tuple[tk.Label, int]] = {}
        for col, (name, bit) in enumerate(FLAGS):
            ttk.Label(flags, text=name).grid(row=0, column=col, padx=5)
            label = self._value_label(flags, 3)
            label.grid(row=1, column=col, padx=5)
            self.flag_labels[name] = (label, bit)
        ttk.Label(flags, foreground="#666", text="sign, zero, aux carry, parity, carry"
                  ).grid(row=2, column=0, columnspan=5, pady=(4, 0))

        inside = ttk.LabelFrame(frame, text="Inside the CPU", padding=6)
        inside.pack(fill="x", pady=(6, 0))
        for row, name in enumerate(("IR", "TMP", "W", "Z", "INTE")):
            ttk.Label(inside, text=name).grid(row=row, column=0, sticky="e", padx=(0, 4))
            self.value_labels[name] = self._value_label(inside, 6)
            self.value_labels[name].grid(row=row, column=1, sticky="w", pady=1)
        self.ir_name = ttk.Label(inside, font=self.fixed)
        self.ir_name.grid(row=0, column=2, sticky="w", padx=6)
        ttk.Label(inside, text="next T-state").grid(row=5, column=0, sticky="e", padx=(0, 4), pady=(4, 0))
        self.next_label = ttk.Label(inside, font=self.fixed)
        self.next_label.grid(row=5, column=1, columnspan=2, sticky="w", pady=(4, 0))

    def _build_memory_panel(self) -> None:
        memory = ttk.LabelFrame(self.root, text="Memory", padding=4)
        memory.grid(row=3, column=0, columnspan=2, sticky="nsew", padx=4, pady=2)
        controls = ttk.Frame(memory)
        controls.pack(side="left", fill="y", padx=(0, 6))
        self.memory_address = tk.StringVar(value="0000")
        entry = ttk.Entry(controls, textvariable=self.memory_address, width=8, font=self.fixed)
        entry.grid(row=0, column=0)
        entry.bind("<Return>", lambda _: self.show_memory_at_entry())
        ttk.Button(controls, text="Go", width=4, command=self.show_memory_at_entry).grid(row=0, column=1)
        for i, name in enumerate(("PC", "SP", "HL")):
            ttk.Button(controls, text=name, width=4,
                       command=lambda n=name: self.show_memory_near(n)).grid(row=1 + i // 2, column=i % 2)
        self.memory_text = self._text(memory, height=MEMORY_ROWS, width=74)

    def _value_label(self, parent: tk.Misc, width: int) -> tk.Label:
        return tk.Label(parent, width=width, font=self.fixed, background=PLAIN,
                        relief="sunken", borderwidth=1)

    def _text(self, parent: tk.Misc, height: int, width: int,
              wrap: Literal["none", "char", "word"] = "none") -> tk.Text:
        frame = ttk.Frame(parent)
        frame.pack(fill="both", expand=True)
        text = tk.Text(frame, height=height, width=width, font=self.fixed, wrap=wrap,
                       background="white", relief="sunken", borderwidth=1, state="disabled")
        scroll = ttk.Scrollbar(frame, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        text.pack(side="left", fill="both", expand=True)
        text.tag_configure("current", background=CURRENT)
        text.tag_configure("changed", background=CHANGED)
        return text

    def _bind_keys(self) -> None:
        for key, action in (("<F5>", self.toggle_run), ("<F10>", self.step_instruction),
                            ("<F11>", self.step_tick), ("<Control-r>", self.reload),
                            ("<Control-o>", self.ask_open)):
            self.root.bind(key, lambda _, a=action: (a(), "break")[1])

    # --- Actions -----------------------------------------------------------------------

    def ask_open(self) -> None:
        initial = self.session.path.parent if self.session.path else DEFAULT_ROM.parent
        name = filedialog.askopenfilename(
            parent=self.root, initialdir=initial, title="Open a ROM",
            filetypes=[("8080 assembly", "*.asm"), ("ROM image", "*.bin"), ("All files", "*.*")])
        if name:
            self.open_file(Path(name))

    def open_file(self, path: Path) -> None:
        self.pause()
        try:
            self.session.load(path)
        except AssemblyError as error:
            messagebox.showerror("Assembly errors", f"{path.name}:\n\n{error}", parent=self.root)
            return
        except (OSError, ValueError) as error:
            messagebox.showerror("Cannot load", f"{path.name}: {error}", parent=self.root)
            return
        self.root.title(f"8080 computer - {path.name}")
        self.program_mode = None
        self.memory_start = 0x0000
        self.refresh()

    def reload(self) -> None:
        if self.session.path:
            self.open_file(self.session.path)

    def reset(self) -> None:
        self.pause()
        self.session.reset()
        self.refresh()

    def step_tick(self) -> None:
        self.pause()
        self.session.step_tick()
        self.refresh()

    def step_instruction(self) -> None:
        self.pause()
        self.session.step_instruction()
        self.refresh()

    def show_screen(self) -> None:
        if self.screen:
            self.screen.show()

    def toggle_run(self) -> None:
        if self.running:
            self.pause()
            self.refresh()
        elif not self.session.stopped:
            self.running = True
            self.credit = 0.0
            self.last_frame = time.perf_counter()
            self.run_button.configure(text="Pause")
            self._frame()

    def pause(self) -> None:
        self.running = False
        if self.after_id:
            self.root.after_cancel(self.after_id)
            self.after_id = None
        self.run_button.configure(text="Run")

    def close(self) -> None:
        self.pause()
        if self.screen:
            self.screen.close()
        self.root.destroy()

    def _frame(self) -> None:
        """One screen update while running: run some T-states, then redraw."""
        self.after_id = None
        if not self.running:
            return
        now = time.perf_counter()
        speed = SPEEDS[self.speed.get()]
        if speed is None:
            started = time.perf_counter()
            self.session.run(self.chunk)
            elapsed = time.perf_counter() - started
            if elapsed > 0:  # aim for FRAME_BUDGET seconds of simulation per frame
                self.chunk = max(100, min(500_000, int(self.chunk * FRAME_BUDGET / elapsed)))
        else:
            self.credit = min(self.credit + speed * (now - self.last_frame), speed * 0.25 + 1)
            ticks = int(self.credit)
            self.credit -= ticks
            if ticks:
                self.session.run(ticks)
        self.last_frame = now
        if self.session.stopped:
            self.pause()
        self.refresh()
        if self.running:
            self.after_id = self.root.after(FRAME_MS, self._frame)

    def show_memory_at_entry(self) -> None:
        text = self.memory_address.get().strip().upper().removesuffix("H")
        try:
            self.memory_start = int(text, 16) & 0xFFF0
        except ValueError:
            return
        self.refresh()

    def show_memory_near(self, register: str) -> None:
        values = self.session.registers()
        value = values["H"] << 8 | values["L"] if register == "HL" else values[register]
        start = (value & 0xFFF0) - 0x30
        self.memory_start = min(max(start, 0), 0x10000 - 16 * MEMORY_ROWS)
        self.memory_address.set(f"{self.memory_start:04X}")
        self.refresh()

    def _console_key(self, event: tk.Event) -> str | None:
        code = key_code(event.char, event.keysym)
        if code is None:
            return None
        self.session.press_key(code)
        return "break"  # the machine prints what it wants; typing does not edit the screen

    # --- Drawing -----------------------------------------------------------------------

    def refresh(self) -> None:
        s = self.session
        values = s.registers()
        for name, label in self.value_labels.items():
            digits = 4 if name in ("SP", "PC") else 1 if name == "INTE" else 2
            label.configure(text=f"{values[name]:0{digits}X}",
                            background=CHANGED if name in s.changed else PLAIN)
        for label, bit in self.flag_labels.values():
            now, before = bool(values["F"] & bit), bool(s.previous["F"] & bit)
            label.configure(text=str(int(now)), background=CHANGED if now != before else PLAIN)
        self.ir_name.configure(text=OPCODES[values["IR"]].mnemonic)
        self.next_label.configure(text=s.next_state())
        self._draw_program()
        self._draw_bus()
        self._draw_memory()
        self._draw_console()
        if self.screen:
            self.screen.draw(self.running)
        name = s.path.name if s.path else "no ROM"
        self.status.configure(text=f"{name}   |   {s.status()}")

    def _draw_program(self) -> None:
        s = self.session
        address = s.current_address()
        line = s.line_of_address.get(address)
        if line is not None:
            if self.program_mode != "listing":
                _set_text(self.program_text, "\n".join(text for _, text in s.listing))
                self.program_mode = "listing"
        else:  # no source for this address (a .bin ROM, or code in RAM): disassemble
            _set_text(self.program_text, "\n".join(text for _, text in s.disassembly(address, 32)))
            self.program_mode = "disassembly"
            line = 0
        _mark_line(self.program_text, line)
        _, text, meaning = s.current_instruction()
        if s.stopped:
            state = "Halted at"
        elif s.halted:
            state = "Waiting for an interrupt at"
        elif s.interrupting:
            state = "Interrupt at"
        else:
            state = "Next:" if s.at_instruction_start else "Running:"
        self.instruction_label.configure(text=f"{state} {address:04X}  {text}   ({meaning})")

    def _draw_bus(self) -> None:
        ticks = list(self.session.history)[-BUS_LINES:]
        _set_text(self.bus_text, "\n".join(str(tick) for tick in ticks))
        if ticks:
            _mark_line(self.bus_text, len(ticks) - 1)

    def _draw_memory(self) -> None:
        s = self.session
        _set_text(self.memory_text, "\n".join(s.hex_dump(self.memory_start, MEMORY_ROWS)))
        for address in s.written:
            offset = (address - self.memory_start) & 0xFFFF
            if offset < 16 * MEMORY_ROWS:
                row, column = divmod(offset, 16)
                start = f"{row + 1}.{6 + 3 * column}"
                self.memory_text.tag_add("changed", start, f"{start}+2c")

    def _draw_console(self) -> None:
        text = self.session.console_text()
        if text == self.shown_console:
            return
        if text.startswith(self.shown_console):  # usually: just new text at the end
            self.console_text.insert("end", text[len(self.shown_console):])
        else:  # a backspace, a reset or a new ROM: redraw it all
            self.console_text.delete("1.0", "end")
            self.console_text.insert("1.0", text)
        self.console_text.see("end")
        self.shown_console = text


def _set_text(widget: tk.Text, content: str) -> None:
    widget.configure(state="normal")
    widget.delete("1.0", "end")
    widget.insert("1.0", content)
    widget.configure(state="disabled")


def _mark_line(widget: tk.Text, index: int) -> None:
    """Highlight line `index` (0-based) and scroll it into view."""
    widget.tag_remove("current", "1.0", "end")
    widget.tag_add("current", f"{index + 1}.0", f"{index + 2}.0")
    widget.see(f"{index + 1}.0")


def _fixed_font(root: tk.Misc) -> tkfont.Font:
    families = set(tkfont.families(root))
    for family in ("Cascadia Mono", "Consolas", "Menlo", "DejaVu Sans Mono", "Courier New"):
        if family in families:
            return tkfont.Font(root, family=family, size=10)
    return tkfont.nametofont("TkFixedFont")
