"""The keyboard's codes (cpu8080/keys.py): from the GUI's keys, and from the terminal."""

import io
import sys

import pytest

from cpu8080 import keys
from cpu8080.computer import Keyboard, escape_code
from cpu8080.keys import (KEY_DELETE, KEY_DOWN, KEY_END, KEY_HOME, KEY_LEFT, KEY_PAGE_DOWN,
                          KEY_PAGE_UP, KEY_RIGHT, KEY_UP, key_code)


def test_the_codes_are_above_ascii_and_all_different():
    codes = [value for name, value in vars(keys).items() if name.startswith("KEY_")]
    assert len(codes) == 9 and len(set(codes)) == 9
    assert all(0x80 <= code <= 0xFF for code in codes)


@pytest.mark.parametrize(("char", "keysym", "code"), [
    ("a", "a", 0x61),
    ("\r", "Return", 0x0D),
    ("\n", "", 0x0D),
    ("\x08", "BackSpace", 0x08),
    ("\x1b", "Escape", 0x1B),
    ("\x13", "s", 0x13),                # Ctrl+S
    ("", "Up", KEY_UP),
    ("", "KP_Down", KEY_DOWN),
    ("", "Prior", KEY_PAGE_UP),
    ("\x7f", "Delete", KEY_DELETE),     # the Delete key, not the DEL character
    ("", "F1", None),
    ("", "Shift_L", None),
    ("\xe9", "eacute", None),           # not ASCII
])
def test_key_code(char, keysym, code):
    assert key_code(char, keysym) == code


@pytest.mark.parametrize(("sequence", "code"), [
    ("A", KEY_UP), ("B", KEY_DOWN), ("C", KEY_RIGHT), ("D", KEY_LEFT),
    ("H", KEY_HOME), ("F", KEY_END), ("1~", KEY_HOME), ("4~", KEY_END),
    ("5~", KEY_PAGE_UP), ("6~", KEY_PAGE_DOWN), ("3~", KEY_DELETE),
    ("1;5A", KEY_UP),                   # Ctrl+Up: the same as Up
    ("3;2~", KEY_DELETE),               # Shift+Delete
    ("Z", -1),                          # Shift+Tab: no such key
    ("15~", -1),                        # F5
])
def test_escape_sequences(sequence, code):
    assert escape_code(sequence) == code


def test_piped_input_skips_characters_outside_ascii():
    keyboard = Keyboard(io.StringIO("a\xe9\nb"))
    assert [keyboard.read() for _ in range(4)] == [0x61, 0x0D, 0x62, None]


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


@pytest.mark.skipif(sys.platform != "win32", reason="the Windows console")
def test_windows_console_keys(monkeypatch):
    import msvcrt
    typed = iter("\xe0H" "\x00S" "x" "\x00;" "\xe0I" "q")  # Up, Delete, x, F1, Page Up, q
    monkeypatch.setattr(msvcrt, "getwch", lambda: next(typed))
    keyboard = Keyboard(Terminal())
    assert [keyboard.read() for _ in range(5)] == [KEY_UP, KEY_DELETE, ord("x"), KEY_PAGE_UP, ord("q")]


@pytest.mark.skipif(sys.platform == "win32", reason="a POSIX terminal")
def test_terminal_escape_sequences():
    import os
    import pty
    import tty
    master, slave = pty.openpty()
    tty.setcbreak(slave)
    os.write(master, b"\x1b[Ax\x1b[3~\x1bOH\x1b[1;5D\x1b[15~y\x1b")  # ... F5 (skipped), y, Esc
    with open(slave, encoding="latin-1") as stream:
        keyboard = Keyboard(stream)
        read = [keyboard.read() for _ in range(7)]
    os.close(master)
    assert read == [KEY_UP, ord("x"), KEY_DELETE, KEY_HOME, KEY_LEFT, ord("y"), 0x1B]
