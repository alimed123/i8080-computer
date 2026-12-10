"""The 8080's monitor: a window that shows video memory, with the mouse and keyboard.

It shows the 80 x 25 characters in video memory (bit 7 = inverse video), the text cursor
where the cursor registers say, and the mouse pointer, which the screen hardware draws
by inverting the character under it. Moving and clicking the PC's mouse over the window
moves and clicks the 8080's mouse; typing in it goes to the 8080's keyboard.

The window is a Canvas, not a Text, so that the box-drawing and block characters can be
drawn as rectangles of whole pixels (cpu8080/boxdraw.py): drawn with the font they would
leave gaps between the rows. Ordinary characters are drawn with the font, a row's run of
them at a time; inverse video and the cursor are rectangles behind them.
"""

import tkinter as tk
from collections.abc import Callable
from tkinter import font as tkfont

from cpu8080 import boxdraw
from cpu8080.keys import key_code
from cpu8080.screen import BUTTON_LEFT, BUTTON_RIGHT, COLUMNS, HIDDEN, INVERSE, ROWS, Screen, glyph

from .session import Session

FOREGROUND = "#d8f8d8"
BACKGROUND = "#101418"
CURSOR = "#5f8f5f"
MARGIN = 8


def _rgb(colour: str) -> tuple[int, int, int]:
    return int(colour[1:3], 16), int(colour[3:5], 16), int(colour[5:7], 16)


def _hex(rgb: tuple[int, int, int]) -> str:
    return "#%02x%02x%02x" % rgb


class ScreenWindow:
    def __init__(self, master: tk.Misc, session: Session, font: tkfont.Font,
                 keys: dict[str, Callable[[], None]]) -> None:
        self.session = session
        self.font = font
        self.cell_w = max(1, font.measure("M"))
        self.cell_h = max(1, font.metrics("linespace"))
        self.window = tk.Toplevel(master)
        self.window.title("8080 screen")
        self.window.resizable(False, False)
        self.window.protocol("WM_DELETE_WINDOW", self.window.withdraw)  # the Screen button brings it back
        self.canvas = tk.Canvas(self.window, width=COLUMNS * self.cell_w + 2 * MARGIN,
                                height=ROWS * self.cell_h + 2 * MARGIN, background=BACKGROUND,
                                borderwidth=0, highlightthickness=0, cursor="tcross", takefocus=True)
        self.canvas.pack()
        self.canvas.bind("<Motion>", self._move)
        for number, button in ((1, BUTTON_LEFT), (3, BUTTON_RIGHT)):
            self.canvas.bind(f"<ButtonPress-{number}>", lambda e, b=button: self._button(e, b, True))
            self.canvas.bind(f"<ButtonRelease-{number}>", lambda e, b=button: self._button(e, b, False))
        self.canvas.bind("<Key>", self._key)
        for key, action in keys.items():  # F5 and so on work here too
            self.window.bind(key, lambda _, a=action: (a(), "break")[1])
        self.shown: tuple | None = None
        self.lines: list[str] = [" " * COLUMNS] * ROWS         # what is on the screen, as text
        self.inverse_cells: set[tuple[int, int]] = set()        # (row, column) shown in inverse video

    # --- What the 8080 sees ------------------------------------------------------------

    def screen_text(self) -> str:
        """The 25 lines of 80 characters now shown (graphics as their characters)."""
        return "\n".join(self.lines)

    def _cell(self, event: tk.Event) -> tuple[int, int]:
        column = (event.x - MARGIN) // self.cell_w
        row = (event.y - MARGIN) // self.cell_h
        return min(max(column, 0), COLUMNS - 1), min(max(row, 0), ROWS - 1)

    def _move(self, event: tk.Event) -> None:
        self.session.computer.bus.screen.mouse.move(*self._cell(event))

    def _button(self, event: tk.Event, button: int, down: bool) -> str:
        mouse = self.session.computer.bus.screen.mouse
        mouse.move(*self._cell(event))
        mouse.set_buttons(mouse.buttons | button if down else mouse.buttons & ~button)
        self.canvas.focus_set()  # so typing goes to the 8080 too
        return "break"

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
        self.canvas.delete("all")
        self.lines, self.inverse_cells = [], set()
        for r, row in enumerate(rows):
            self.lines.append("".join(glyph(byte) for byte in row))
            self._draw_row(r, row, pointer, cursor if screen.cursor_column != HIDDEN else None)

    def _draw_row(self, r: int, row, pointer: tuple[int, int] | None, cursor: tuple[int, int] | None) -> None:
        w, h = self.cell_w, self.cell_h
        y = MARGIN + r * h
        paper_runs: list[list] = []   # [first column, last column, colour] of what is not the background
        text_run: list = []           # [first column, text, colour] of the ordinary characters
        graphics: list[tuple[int, str, str, str]] = []

        def flush_text() -> None:
            if text_run:
                if text_run[1].strip():
                    self.canvas.create_text(MARGIN + text_run[0] * w, y, text=text_run[1], anchor="nw",
                                            font=self.font, fill=text_run[2])
                text_run.clear()

        cells = []
        for c, byte in enumerate(row):
            inverse = bool(byte & INVERSE) != (pointer == (r, c))  # the pointer inverts its cell
            if inverse:
                self.inverse_cells.add((r, c))
            at_cursor = cursor == (r, c) and c < COLUMNS
            paper = FOREGROUND if inverse else CURSOR if at_cursor else BACKGROUND
            ink = BACKGROUND if inverse else FOREGROUND
            cells.append((c, glyph(byte), paper, ink))
            if paper != BACKGROUND:
                if paper_runs and paper_runs[-1][1] == c - 1 and paper_runs[-1][2] == paper:
                    paper_runs[-1][1] = c
                else:
                    paper_runs.append([c, c, paper])
        for first, last, colour in paper_runs:
            self.canvas.create_rectangle(MARGIN + first * w, y, MARGIN + (last + 1) * w, y + h,
                                         fill=colour, width=0)
        for c, char, paper, ink in cells:
            if boxdraw.is_graphic(char):
                flush_text()
                graphics.append((c, char, paper, ink))
                continue
            if text_run and text_run[2] != ink:
                flush_text()
            if not text_run:
                text_run[:] = [c, "", ink]
            text_run[1] += char
        flush_text()
        for c, char, paper, ink in graphics:
            x = MARGIN + c * w
            for x0, y0, x1, y1, opacity in boxdraw.shapes(char, w, h) or ():
                colour = _hex(boxdraw.blend(_rgb(ink), _rgb(paper), opacity))
                self.canvas.create_rectangle(x + x0, y + y0, x + x1, y + y1, fill=colour, width=0)

    def show(self) -> None:
        self.window.deiconify()
        self.window.lift()

    def close(self) -> None:
        self.window.destroy()
