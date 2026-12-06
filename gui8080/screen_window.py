"""The 8080's monitor: a window that shows video memory, with the mouse and keyboard.

It shows the 80 x 25 characters in video memory (bit 7 = inverse video), the text cursor
where the cursor registers say, and the mouse pointer, which the screen hardware draws
by inverting the character under it. Moving and clicking the PC's mouse over the window
moves and clicks the 8080's mouse; typing in it goes to the 8080's keyboard.
"""

import tkinter as tk
from collections.abc import Callable
from tkinter import font as tkfont

from cpu8080.keys import key_code
from cpu8080.screen import BUTTON_LEFT, BUTTON_RIGHT, COLUMNS, HIDDEN, INVERSE, ROWS, Screen, glyph

from .session import Session

FOREGROUND = "#d8f8d8"
BACKGROUND = "#101418"
CURSOR = "#5f8f5f"


class ScreenWindow:
    def __init__(self, master: tk.Misc, session: Session, font: tkfont.Font,
                 keys: dict[str, Callable[[], None]]) -> None:
        self.session = session
        self.window = tk.Toplevel(master)
        self.window.title("8080 screen")
        self.window.resizable(False, False)
        self.window.protocol("WM_DELETE_WINDOW", self.window.withdraw)  # the Screen button brings it back
        self.text = tk.Text(self.window, width=COLUMNS, height=ROWS, font=font, wrap="none",
                            foreground=FOREGROUND, background=BACKGROUND, borderwidth=8,
                            relief="flat", cursor="tcross", insertwidth=0, takefocus=True)
        self.text.pack()
        self.text.tag_configure("inverse", foreground=BACKGROUND, background=FOREGROUND)
        self.text.tag_configure("cursor", background=CURSOR)
        self.text.bind("<Motion>", self._move)
        for number, button in ((1, BUTTON_LEFT), (3, BUTTON_RIGHT)):
            self.text.bind(f"<ButtonPress-{number}>", lambda e, b=button: self._button(e, b, True))
            self.text.bind(f"<ButtonRelease-{number}>", lambda e, b=button: self._button(e, b, False))
        self.text.bind("<Key>", self._key)
        for key, action in keys.items():  # F5 and so on work here too
            self.window.bind(key, lambda _, a=action: (a(), "break")[1])
        self.shown: tuple | None = None

    # --- What the 8080 sees ------------------------------------------------------------

    def _cell(self, event: tk.Event) -> tuple[int, int]:
        line, column = self.text.index(f"@{event.x},{event.y}").split(".")
        return min(int(column), COLUMNS - 1), min(int(line) - 1, ROWS - 1)

    def _move(self, event: tk.Event) -> None:
        self.session.computer.bus.screen.mouse.move(*self._cell(event))

    def _button(self, event: tk.Event, button: int, down: bool) -> str:
        mouse = self.session.computer.bus.screen.mouse
        mouse.move(*self._cell(event))
        mouse.set_buttons(mouse.buttons | button if down else mouse.buttons & ~button)
        self.text.focus_set()  # so typing goes to the 8080 too
        return "break"         # (no text selection)

    def _key(self, event: tk.Event) -> str | None:
        code = key_code(event.char, event.keysym)
        if code is None:
            return None  # not a key the 8080's keyboard has (F5 and so on: see above)
        self.session.press_key(code)
        return "break"

    # --- Drawing -------------------------------------------------------------------------

    def draw(self, running: bool) -> None:
        bus = self.session.computer.bus
        screen, mouse = bus.screen, bus.screen.mouse
        rows = Screen.rows(bus.memory)
        pointer = (mouse.row, mouse.column) if mouse.pointer else None
        cursor = (screen.cursor_row, screen.cursor_column)
        title = "8080 screen" if running else "8080 screen - paused (press F5 to run)"
        state = (rows, pointer, cursor, title)
        if state == self.shown:
            return
        self.shown = state
        self.window.title(title)
        self.text.delete("1.0", "end")
        for r, row in enumerate(rows):
            line: list[tuple[str, bool]] = []
            for c, byte in enumerate(row):
                inverse = bool(byte & INVERSE) != (pointer == (r, c))  # the pointer inverts its cell
                line.append((glyph(byte), inverse))
            for inverse, run in _runs(line):
                self.text.insert("end", run, ("inverse",) if inverse else ())
            if r < ROWS - 1:
                self.text.insert("end", "\n")
        if screen.cursor_column != HIDDEN and screen.cursor_column < COLUMNS and screen.cursor_row < ROWS:
            start = f"{screen.cursor_row + 1}.{screen.cursor_column}"
            self.text.tag_add("cursor", start, f"{start}+1c")

    def show(self) -> None:
        self.window.deiconify()
        self.window.lift()

    def close(self) -> None:
        self.window.destroy()


def _runs(line: list[tuple[str, bool]]) -> list[tuple[bool, str]]:
    """Group the characters of a line into runs of the same video (normal or inverse)."""
    runs: list[tuple[bool, str]] = []
    for char, inverse in line:
        if runs and runs[-1][0] == inverse:
            runs[-1] = (inverse, runs[-1][1] + char)
        else:
            runs.append((inverse, char))
    return runs
