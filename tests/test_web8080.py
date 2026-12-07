"""The glue the browser demo runs (web8080/), checked without a browser."""

import pytest

from cpu8080.keys import KEY_DELETE, KEY_UP
from fs8080 import FileSystem
from web8080 import WebMachine, browser_key_code, help_lines
from web8080.machine import glyphs

PROMPT = "> "


@pytest.fixture(scope="module")
def booted() -> WebMachine:
    machine = WebMachine()
    machine.run(2_000_000, max_seconds=30)
    return machine


def last_rows(machine: WebMachine) -> str:
    return "\n".join(row.rstrip() for row in machine.screen_text()).strip()


@pytest.mark.parametrize(("key", "ctrl", "code"), [
    ("a", False, ord("a")), ("Z", False, ord("Z")), (" ", False, 0x20),
    ("Enter", False, 0x0D), ("Backspace", False, 0x08), ("Escape", False, 0x1B),
    ("ArrowUp", False, KEY_UP), ("Delete", False, KEY_DELETE),
    ("s", True, 0x13), ("S", True, 0x13),
    ("Shift", False, None), ("F1", False, None), ("é", False, None), ("1", True, None),
])
def test_browser_keys(key, ctrl, code):
    assert browser_key_code(key, ctrl) == code


def test_boots_to_the_prompt(booted):
    text = last_rows(booted)
    assert "8080 OS" in text
    assert text.endswith(PROMPT.strip())


def test_typing_a_command_shows_its_answer(booted):
    booted.type_text("SUM 100\n")
    booted.run(5_000_000, max_seconds=30)
    assert "Sum of 1 to 100 = 5050" in last_rows(booted)


def test_dir_lists_the_starter_disk(booted):
    booted.type_text("DIR\n")
    booted.run(5_000_000, max_seconds=30)
    text = last_rows(booted)
    for name in ("README.TXT", "HI.COM", "EDIT.COM"):
        assert name in text


def test_a_saved_file_lands_on_the_disk(booted):
    booted.type_text("SAVE MINE 0 10\n")
    booted.run(5_000_000, max_seconds=30)
    assert FileSystem(booted.disk_bytes()).read("MINE") == booted.rom[:0x10]


def test_video_is_the_screen_and_its_registers(booted):
    video = booted.video()
    assert len(video) == 80 * 25 + 5
    assert video[:80] == bytes(booted.computer.bus.memory[0xE000:0xE050])


def test_mouse_moves_and_clicks(booted):
    booted.mouse(10, 5, 1)
    mouse = booted.computer.bus.screen.mouse
    assert (mouse.column, mouse.row, mouse.buttons) == (10, 5, 1)
    booted.mouse(10, 5, 0)
    assert mouse.buttons == 0


def test_run_respects_its_cycle_budget():
    machine = WebMachine()
    assert machine.run(1_000, max_seconds=5) <= 1_000 + 20  # at most one instruction over


def test_reset_keeps_the_disk(booted):
    booted.reset()
    booted.run(2_000_000, max_seconds=30)
    assert "MINE" in [e.name for e in FileSystem(booted.disk_bytes()).entries()]
    booted.power_on(fresh_disk=True)
    assert "MINE" not in [e.name for e in FileSystem(booted.disk_bytes()).entries()]


def test_state_has_the_registers(booted):
    state = booted.state()
    for name in ("A", "B", "C", "D", "E", "H", "L", "F", "SP", "PC", "next", "cycles"):
        assert name in state


def test_help_comes_from_the_shell_source():
    lines = help_lines()
    assert lines[0].startswith("Commands")
    assert any(line.strip().startswith("DIR") for line in lines)
    assert any(line.strip().startswith("EDIT name") for line in lines)


def test_glyphs_are_the_font_rom():
    table = glyphs()
    assert len(table) == 128 and table[0x41] == "A" and table[0x01] == "┌"
