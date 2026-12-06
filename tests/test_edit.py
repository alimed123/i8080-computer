"""EDIT.COM, the text editor (os8080/files/EDIT.ASM), run by the OS from a disk.

Each test boots the OS, starts EDIT, presses keys, and looks at the screen, at where
the cursor is, and at what was saved on the disk.
"""

import os

import pytest

from asm8080 import assemble_file
from cpu8080.computer import Computer
from cpu8080.keys import (KEY_DELETE, KEY_DOWN, KEY_END, KEY_HOME, KEY_LEFT, KEY_PAGE_DOWN,
                          KEY_PAGE_UP, KEY_RIGHT, KEY_UP)
from fs8080 import FileSystem
from fs8080.starter import FILES
from test_files import boot, disk_image, with_files
from test_screen import cursor, screen_text

PROGRAM = assemble_file(FILES / "EDIT.ASM")
EDIT_COM = PROGRAM.image()[1]
CTRL_S, ESC, BS, TAB = 0x13, 0x1B, 0x08, 0x09
BUFFER = 0xE000 - 0x3000  # the most text EDIT can hold
TEXT_ROWS = 23


def keys(*presses: str | int) -> bytes:
    """Key presses: text is typed as it is ("\\r" is Enter), numbers are key codes."""
    out = bytearray()
    for press in presses:
        out += press.encode("latin-1") if isinstance(press, str) else bytes([press])
    return bytes(out)


def press(machine: Computer, *presses: str | int) -> None:
    machine.console.keys.extend(keys(*presses))
    machine.run(max_cycles=100_000_000, until_idle=True)
    assert not machine.console.keys, "not every key was taken"


def edit(sectors: int = 400, command: str = "edit notes.txt", **files: bytes) -> Computer:
    """Boot with EDIT.COM and `files` on the disk, and start EDIT."""
    machine = boot(with_files(sectors=sectors, EDIT_COM=EDIT_COM, **files))
    press(machine, command + "\r")
    return machine


def saved(machine: Computer, name: str = "NOTES.TXT") -> bytes:
    return FileSystem(disk_image(machine)).read(name)


def text_rows(machine: Computer) -> list[str]:
    return screen_text(machine)[1:1 + TEXT_ROWS]


def status(machine: Computer) -> str:
    return screen_text(machine)[-1].strip()


def test_the_program_fits_below_its_text():
    assert PROGRAM.image()[0] == 0x2100
    assert PROGRAM.symbols["PROGEND"] <= PROGRAM.symbols["BUF"] == 0x3000


# --- Showing a file ------------------------------------------------------------------


def test_shows_the_file():
    machine = edit(NOTES_TXT=b"first line\r\nsecond\r\n")
    screen = screen_text(machine)
    assert screen[0].strip() == "EDIT  NOTES.TXT"
    assert text_rows(machine)[:3] == ["first line", "second", ""]
    assert all(row == "" for row in text_rows(machine)[3:])
    assert "Ctrl+S save" in status(machine) and status(machine).endswith("Line 1  Col 1")
    assert cursor(machine) == (1, 0)
    assert machine.bus.memory[0xE000] & 0x80 and machine.bus.memory[0xE000 + 24 * 80] & 0x80  # inverse bars


def test_tabs_and_odd_characters():
    machine = edit(NOTES_TXT=b"a\tb\x01c\xffd")
    assert text_rows(machine)[0] == "a       b?c?d"  # (the odd ones show as an inverse ?)
    row = machine.bus.memory[0xE000 + 80:0xE000 + 160]
    assert row[9] == ord("?") | 0x80 and row[11] == ord("?") | 0x80
    press(machine, KEY_RIGHT, KEY_RIGHT)
    assert cursor(machine) == (1, 8) and status(machine).endswith("Col 9")


# --- Typing and saving ---------------------------------------------------------------


def test_a_new_file():
    machine = edit()
    assert status(machine).startswith("A new file")
    press(machine, "hello\rworld", CTRL_S)
    assert saved(machine) == b"hello\r\nworld"  # a new file gets CR LF line ends
    assert screen_text(machine)[0].strip() == "EDIT  NOTES.TXT"
    assert status(machine).startswith("Saved")
    press(machine, "!")
    assert screen_text(machine)[0].strip() == "EDIT  NOTES.TXT  (changed)"
    assert status(machine).startswith("Ctrl+S save")  # a key clears the message


@pytest.mark.parametrize(("content", "after"), [
    (b"one\r\ntwo\r\n", b"Xone\r\ntwo\r\n"),     # CR LF line ends stay CR LF...
    (b"one\ntwo\n", b"Xone\ntwo\n"),             # ...and LF stays LF
    (b"", b"X"),
    (b"no line end", b"Xno line end"),
])
def test_saving_keeps_the_line_ends(content, after):
    machine = edit(NOTES_TXT=content)
    press(machine, "X", CTRL_S)
    assert saved(machine) == after
    press(machine, "Y", CTRL_S)  # and again: the text and the cursor are as they were
    assert saved(machine) == b"XY" + after[1:]


def test_leaving_goes_back_to_the_shell():
    machine = edit(NOTES_TXT=b"text")
    press(machine, ESC)
    assert machine.console.text.endswith("> ")
    assert screen_text(machine)[0] == ">"  # the screen was cleared


def test_leaving_with_changes_asks_first():
    machine = edit(NOTES_TXT=b"text")
    press(machine, "new ", ESC)
    assert status(machine).startswith("Save the changes?")
    press(machine, ESC)                       # Esc: back to editing
    assert status(machine).startswith("Ctrl+S save")
    press(machine, ESC, "n")                  # N: leave without saving
    assert machine.console.text.endswith("> ") and saved(machine) == b"text"


def test_leaving_and_saving():
    machine = edit(NOTES_TXT=b"text")
    press(machine, "new ", ESC, "y")
    assert machine.console.text.endswith("> ") and saved(machine) == b"new text"


# --- Moving and changing -------------------------------------------------------------


def test_moving_around():
    machine = edit(NOTES_TXT=b"abcdef\r\nxy\r\n123456789\r\n")
    press(machine, KEY_RIGHT, KEY_RIGHT, KEY_RIGHT, KEY_RIGHT)    # line 1, column 4
    press(machine, KEY_DOWN)                                      # xy is shorter: its end
    assert cursor(machine) == (2, 2)
    press(machine, KEY_DOWN)                                      # back to column 4
    assert cursor(machine) == (3, 4) and status(machine).endswith("Line 3  Col 5")
    press(machine, KEY_END, "!", KEY_HOME, "<", KEY_UP, KEY_UP, KEY_END, KEY_LEFT, "*")
    press(machine, CTRL_S)
    assert saved(machine) == b"abcde*f\r\nxy\r\n<123456789!\r\n"


def test_up_on_the_first_line_and_down_on_the_last():
    machine = edit(NOTES_TXT=b"abc\r\ndef")
    press(machine, KEY_RIGHT, KEY_UP)
    assert cursor(machine) == (1, 1)
    press(machine, KEY_DOWN, KEY_DOWN)
    assert cursor(machine) == (2, 3)
    press(machine, KEY_LEFT, KEY_LEFT, KEY_LEFT, KEY_LEFT, KEY_LEFT, KEY_LEFT, KEY_LEFT)
    assert cursor(machine) == (1, 0)  # left stops at the start of the text


def test_backspace_and_delete_join_lines():
    machine = edit(NOTES_TXT=b"one\r\ntwo\r\nthree\r\n")
    press(machine, KEY_DOWN, BS)            # at the start of "two": joins it to "one"
    assert text_rows(machine)[:3] == ["onetwo", "three", ""]
    assert cursor(machine) == (1, 3)
    press(machine, KEY_END, KEY_DELETE)     # at the end of "onetwo": joins "three"
    assert text_rows(machine)[:2] == ["onetwothree", ""]
    press(machine, BS, BS, KEY_LEFT, KEY_DELETE, CTRL_S)  # "onet|three", "one|tthree"
    assert saved(machine) == b"onethree\r\n"


def test_a_click_puts_the_cursor_there():
    machine = edit(NOTES_TXT=b"first\r\nsecond\r\nthird\r\n")
    machine.bus.screen.mouse.click(3, 2)  # column 3 of row 2: "second"
    press(machine)
    assert cursor(machine) == (2, 3)
    press(machine, "-")
    machine.bus.screen.mouse.click(40, 1)  # past the end of "first"
    press(machine)
    assert cursor(machine) == (1, 5)
    machine.bus.screen.mouse.click(2, 20)  # below the text: the last line (empty)
    press(machine)
    assert cursor(machine) == (4, 0)
    press(machine, CTRL_S)
    assert saved(machine) == b"first\r\nsec-ond\r\nthird\r\n"


# --- Scrolling -----------------------------------------------------------------------


def test_scrolling_down_and_up():
    lines = b"".join(b"line %d\r\n" % n for n in range(1, 101))
    machine = edit(NOTES_TXT=lines)
    press(machine, *[KEY_DOWN] * 30)
    assert status(machine).endswith("Line 31  Col 1")
    rows = text_rows(machine)
    assert rows[-1] == "line 31" and rows[0] == "line 9"  # it scrolled just enough
    assert cursor(machine) == (TEXT_ROWS, 0)
    press(machine, KEY_PAGE_DOWN)
    assert status(machine).endswith("Line 53  Col 1") and text_rows(machine)[-1] == "line 53"
    press(machine, KEY_PAGE_UP, KEY_PAGE_UP)
    assert status(machine).endswith("Line 9  Col 1") and text_rows(machine)[0] == "line 9"
    press(machine, KEY_UP)
    assert text_rows(machine)[0] == "line 8" and cursor(machine) == (1, 0)


def test_a_long_line_scrolls_sideways():
    line = bytes(range(0x30, 0x30 + 70)) * 3  # 210 characters
    machine = edit(NOTES_TXT=line + b"\r\nshort\r\n")
    press(machine, KEY_END)
    row, column = cursor(machine)
    assert row == 1 and column < 80 and status(machine).endswith("Col 211")
    shown = text_rows(machine)[0]
    assert line.decode().endswith(shown) and len(shown) == column
    assert text_rows(machine)[1] == ""  # "short" is left of the screen now
    press(machine, KEY_HOME)
    assert cursor(machine) == (1, 0) and text_rows(machine)[0] == line[:80].decode()


# --- Limits and errors ---------------------------------------------------------------


@pytest.mark.parametrize(("command", "message"), [
    ("edit", "Use: EDIT name (for example EDIT NOTES.TXT)"),
    ("edit a*b", "Bad file name (use NAME or NAME.EXT)"),
    ("edit abcdefgh.txtx", "Bad file name (use NAME or NAME.EXT)"),
])
def test_errors_before_editing(command, message):
    machine = edit(command=command)
    assert machine.console.text.replace("\r", "").endswith(f"{message}\n> ")


def test_a_file_too_big_to_edit():
    machine = edit(NOTES_TXT=bytes(BUFFER + 1))
    assert machine.console.text.replace("\r", "").endswith("The file is too big to edit\n> ")


@pytest.mark.skipif(os.environ.get("CPU8080_SLOW_TESTS") != "1",
                    reason="takes half a minute; set CPU8080_SLOW_TESTS=1 to run")
def test_no_more_room():
    # A file that only just fits: there must be room for a CR on every line when it is
    # saved (none here), and 2 bytes more. (Loading and saving 45 KB at the 8080's own
    # speed takes a few seconds of its time: about 20 million T-states.)
    machine = edit(sectors=600, NOTES_TXT=b"x" * (BUFFER - 4))
    press(machine, "abc")
    assert status(machine).startswith("Ctrl+S save")
    press(machine, "d")
    assert status(machine).startswith("No more room")
    press(machine, CTRL_S)
    assert saved(machine) == b"abc" + b"x" * (BUFFER - 4)
