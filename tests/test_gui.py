"""Smoke test for the window: build it, click through it, check what it shows.

Skipped where no display is available.
"""

import tkinter as tk
from pathlib import Path

import pytest

from cpu8080.keys import KEY_DELETE, KEY_PAGE_DOWN, KEY_UP
from gui8080.app import DEFAULT_ROM, App


@pytest.fixture(scope="module")
def tk_root():
    # One Tk for the whole module: starting Tk again and again in one process is
    # unreliable on Windows. Each test gets its own window (a Toplevel) instead.
    try:
        root = tk.Tk()
    except tk.TclError as error:
        pytest.skip(f"no display: {error}")
    root.withdraw()
    yield root
    root.destroy()


@pytest.fixture
def app(tk_root):
    window = tk.Toplevel(tk_root)
    window.withdraw()
    application = App(window, DEFAULT_ROM)
    application.screen.window.withdraw()  # the screen window is there, but not shown
    yield application
    application.close()


def text_of(widget: tk.Text) -> str:
    return widget.get("1.0", "end-1c")


def test_starts_at_the_reset_address(app):
    assert app.value_labels["PC"].cget("text") == "0000"
    assert "JMP     BOOT" in app.program_text.get("current.first", "current.last")
    assert app.instruction_label.cget("text").startswith("Next: 0000  JMP")


def test_stepping_highlights_changes(app):
    app.step_instruction()
    assert app.value_labels["PC"].cget("background") != "white"
    assert app.value_labels["A"].cget("background") == "white"
    app.step_tick()
    assert "M1 T1" in text_of(app.bus_text).splitlines()[-1]


def run_frames_until(app: App, text: str, frames: int = 300) -> None:
    """Drive the run loop ourselves (instead of waiting for the timer) until `text` shows."""
    for _ in range(frames):
        app._frame()
        if text in text_of(app.console_text):
            return
    raise AssertionError(f"{text!r} did not appear; the console shows:\n{text_of(app.console_text)}")


def key_event(char: str, keysym: str = "") -> tk.Event:
    """A key press, as Tk reports it: what it types (maybe nothing), and the key's name."""
    event = tk.Event()
    event.char, event.keysym = char, keysym
    return event


def type_keys(app: App, keys: str) -> None:
    for char in keys:
        app._console_key(key_event(char))


def test_running_and_typing_a_command(app):
    app.speed.set("as fast as possible")
    app.toggle_run()
    assert app.run_button.cget("text") == "Pause"
    run_frames_until(app, "> ")
    type_keys(app, "sum 100\r")
    run_frames_until(app, "Sum of 1 to 100 = 5050")
    app.pause()
    assert app.run_button.cget("text") == "Run"


def test_running_a_program_that_halts(app):
    app.open_file(Path(__file__).parent / "programs" / "hello.asm")
    app.speed.set("as fast as possible")
    app.toggle_run()
    while app.running:
        app._frame()
    assert text_of(app.console_text) == "HELLO, 8080!"
    assert app.instruction_label.cget("text").startswith("Halted at")
    assert app.run_button.cget("text") == "Run"


def test_backspace_redraws_the_console(app):
    app.session.computer.console.output.extend(b"abc")
    app.refresh()
    app.session.computer.console.output.extend(b"\x08 \x08")  # how the OS rubs out a character
    app.refresh()
    assert text_of(app.console_text) == "ab "  # a terminal keeps the space it was rubbed out with


def test_reset_clears_the_console(app):
    app.session.run(150_000)  # past clearing the screen and printing the banner
    app.refresh()
    assert text_of(app.console_text)
    app.reset()
    assert text_of(app.console_text) == ""
    assert app.value_labels["PC"].cget("text") == "0000"


def test_memory_jumps(app):
    for _ in range(100):  # up to the first CALL, which pushes onto the stack at FFFEH
        app.step_instruction()
        if app.session.registers()["SP"]:
            break
    app.show_memory_near("SP")
    assert app.memory_address.get() == "FF80"  # as close to the top as 8 rows allow
    assert "changed" in app.memory_text.tag_names("8.48")  # the pushed byte at FFFEH
    app.memory_address.set("2000H")
    app.show_memory_at_entry()
    assert text_of(app.memory_text).startswith("2000  ")


def run_until_on_screen(app: App, text: str, frames: int = 300) -> None:
    for _ in range(frames):
        app._frame()
        if text in app.screen.screen_text():
            return
    raise AssertionError(f"{text!r} did not appear on the screen:\n{app.screen.screen_text()}")


def test_screen_window_shows_video_memory(app):
    assert app.screen.window.title().endswith("paused (press F5 to run)")
    app.speed.set("as fast as possible")
    app.toggle_run()
    run_until_on_screen(app, "> ")
    lines = app.screen.screen_text().splitlines()
    assert len(lines) == 25 and all(len(line) == 80 for line in lines)
    assert lines[0].startswith("8080 OS v0.7")
    assert app.screen.window.title() == "8080 screen"
    app.pause()


def test_mouse_pointer_shows_as_an_inverted_cell(app):
    app.session.run(200_000)  # booted: the OS has turned the pointer on
    app.session.computer.bus.screen.mouse.move(10, 5)
    app.refresh()
    assert (5, 10) in app.screen.inverse_cells   # (row, column), counting from 0
    assert (5, 11) not in app.screen.inverse_cells


def test_clicking_in_the_screen_window(tk_root):
    from cpu8080.disk import Disk
    from cpu8080.screen import BUTTON_LEFT
    from fs8080 import FileSystem
    from fs8080.starter import starter_image

    disk = Disk(sectors=len(starter_image()) // 256)
    disk.data[:] = starter_image()
    window = tk.Toplevel(tk_root)
    window.withdraw()
    app = App(window, DEFAULT_ROM, disk)
    app.screen.window.withdraw()
    try:
        app.speed.set("as fast as possible")
        app.toggle_run()
        run_until_on_screen(app, "> ")
        for char in "files\r":  # typed into the screen window
            app.screen._key(key_event(char))
        run_until_on_screen(app, "Esc leaves.")  # the help bar: drawn last
        i = [e.name for e in FileSystem(starter_image()).entries()].index("HI.COM")
        where = (1 + 13 * (i % 6) + 5, 2 + 5 * (i // 6) + 1)  # the middle of its icon
        app.screen._cell = lambda event: where  # where the click lands (no real window here)
        app.screen._button(tk.Event(), BUTTON_LEFT, True)
        app.screen._button(tk.Event(), BUTTON_LEFT, False)
        run_until_on_screen(app, "Hi! I was loaded from the disk.")
    finally:
        app.close()


def test_typing_in_the_console_sends_keys(app):
    assert app._console_key(key_event("x", "x")) == "break"
    assert list(app.session.computer.console.keys) == [ord("x")]


def test_keys_that_type_nothing_send_their_codes(app):
    keys = app.session.computer.console.keys
    assert app.screen._key(key_event("", "Up")) == "break"
    assert app.screen._key(key_event("\x7f", "Delete")) == "break"  # its code, not DEL
    assert app._console_key(key_event("", "Next")) == "break"
    assert list(keys) == [KEY_UP, KEY_DELETE, KEY_PAGE_DOWN]
    assert app.screen._key(key_event("", "F5")) is None  # not the 8080's: F5 runs and pauses
    assert app.screen._key(key_event("", "Shift_L")) is None
    assert len(keys) == 3


def video_code(app, row: int, column: int, code: int) -> None:
    from cpu8080.screen import SCREEN_START
    app.session.computer.bus.memory[SCREEN_START + row * 80 + column] = code


def rectangles(app, fill: str) -> list[tuple[int, ...]]:
    canvas = app.screen.canvas
    return sorted(tuple(int(v) for v in canvas.coords(item)) for item in canvas.find_all()
                  if canvas.type(item) == "rectangle" and canvas.itemcget(item, "fill") == fill)


def test_box_drawing_characters_are_rectangles_that_meet_between_rows(app):
    from gui8080.screen_window import FOREGROUND, MARGIN
    w, h = app.screen.cell_w, app.screen.cell_h
    for row in (3, 4, 5):
        video_code(app, row, 7, 0x06)      # │ in three rows
    video_code(app, 3, 9, 0x01)            # ┌ ─ ┐ along the top of a box
    video_code(app, 3, 10, 0x05)
    video_code(app, 3, 11, 0x02)
    app.screen.shown = None
    app.refresh()
    lines = rectangles(app, FOREGROUND)
    x = MARGIN + 7 * w
    column = [r for r in lines if r[0] >= x and r[2] <= x + w]
    assert len(column) == 3
    assert len({(r[0], r[2]) for r in column}) == 1                       # the same columns of pixels
    assert [r[3] for r in column[:-1]] == [r[1] for r in column[1:]]    # each row ends where the next begins
    assert column[0][1] == MARGIN + 3 * h and column[-1][3] == MARGIN + 6 * h  # edge to edge
    top = [r for r in lines if r[1] >= MARGIN + 3 * h and r[0] >= MARGIN + 10 * w and r[2] <= MARGIN + 11 * w]
    assert len(top) == 1 and top[0][0] == MARGIN + 10 * w and top[0][2] == MARGIN + 11 * w  # ─ fills its cell's width
    assert "│" in app.screen.screen_text().splitlines()[4]


def test_inverse_video_and_the_cursor_are_rectangles_behind_the_text(app):
    from gui8080.screen_window import FOREGROUND, MARGIN
    for column, char in enumerate("Hi"):
        video_code(app, 2, column, ord(char) | 0x80)
    app.screen.shown = None
    app.refresh()
    w, h = app.screen.cell_w, app.screen.cell_h
    assert (MARGIN, MARGIN + 2 * h, MARGIN + 2 * w, MARGIN + 3 * h) in rectangles(app, FOREGROUND)  # one run
    assert {(2, 0), (2, 1)} <= app.screen.inverse_cells
    assert app.screen.screen_text().splitlines()[2].startswith("Hi")
