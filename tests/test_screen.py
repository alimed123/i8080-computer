"""The text screen and the mouse: the hardware, the OS's screen driver, and FILES."""

import pytest

from cpu8080.bus import Bus
from cpu8080.computer import Computer
from cpu8080.interrupts import RST_2, RST_3, SOURCE_KEYBOARD, SOURCE_MOUSE
from cpu8080.keys import KEY_DOWN, KEY_LEFT, KEY_RIGHT, KEY_UP
from cpu8080.screen import (
    BUTTON_LEFT,
    BUTTON_RIGHT,
    COLUMNS,
    CURSOR_COLUMN,
    CURSOR_ROW,
    MOUSE_BUTTONS,
    MOUSE_COLUMN,
    MOUSE_POINTER,
    MOUSE_PRESSES,
    MOUSE_ROW,
    ROWS,
    SCREEN_START,
    GRAPHICS,
    Mouse,
    Screen,
    glyph,
)
from fs8080 import FileSystem
from fs8080.starter import starter_image
from test_boot import PROGRAM, ROM, call
from test_files import boot, with_files
from test_shell import type_line


def screen_text(machine: Computer) -> list[str]:
    return [row.rstrip() for row in Screen.text(machine.bus.memory)]


def cursor(machine: Computer) -> tuple[int, int]:
    return machine.bus.screen.cursor_row, machine.bus.screen.cursor_column


def run(machine: Computer, keys: bytes = b"") -> None:
    machine.console.keys.extend(keys)
    machine.run(max_cycles=20_000_000, until_idle=True)


# --- The hardware --------------------------------------------------------------------


def test_mouse_moves_stay_on_the_screen():
    mouse = Mouse()
    mouse.move(200, -5)
    assert (mouse.column, mouse.row) == (COLUMNS - 1, 0)


def test_presses_are_latched_until_read():
    mouse = Mouse()
    mouse.click(3, 4, BUTTON_LEFT)  # pressed and let go again
    assert mouse.buttons == 0 and mouse.pending
    assert mouse.take_presses() == BUTTON_LEFT
    assert mouse.take_presses() == 0


def test_screen_and_mouse_ports():
    bus = Bus()
    bus.write_io(CURSOR_COLUMN, 12)
    bus.write_io(CURSOR_ROW, 7)
    bus.write_io(MOUSE_POINTER, 1)
    assert (bus.read_io(CURSOR_COLUMN), bus.read_io(CURSOR_ROW), bus.read_io(MOUSE_POINTER)) == (12, 7, 1)
    bus.screen.mouse.move(40, 20)
    bus.screen.mouse.set_buttons(BUTTON_RIGHT)
    assert (bus.read_io(MOUSE_COLUMN), bus.read_io(MOUSE_ROW)) == (40, 20)
    assert bus.read_io(MOUSE_BUTTONS) == BUTTON_RIGHT
    assert bus.read_io(MOUSE_BUTTONS) == BUTTON_RIGHT  # reading the buttons changes nothing...
    assert bus.read_io(MOUSE_PRESSES) == BUTTON_RIGHT
    assert bus.read_io(MOUSE_PRESSES) == 0             # ...reading the presses clears them


def test_mouse_interrupts_after_the_keyboard():
    bus = Bus()
    bus.interrupts.mask = SOURCE_KEYBOARD | SOURCE_MOUSE
    bus.screen.mouse.click(1, 1)
    bus.console.keys.append(ord("k"))
    assert bus.acknowledge_interrupt() == RST_2
    bus.console.keys.clear()
    assert bus.acknowledge_interrupt() == RST_3
    assert not bus.screen.mouse.pending  # taken


def test_video_memory_as_text():
    memory = bytearray(0x10000)
    memory[SCREEN_START:SCREEN_START + 3] = b"Hi" + bytes([ord("!") | 0x80])
    memory[SCREEN_START + COLUMNS:SCREEN_START + COLUMNS + 4] = bytes([0x01, 0x05, 0x02, 0x7F])
    rows = Screen.text(memory)
    assert len(rows) == ROWS and all(len(r) == COLUMNS for r in rows)
    assert rows[0].startswith("Hi!") and rows[1].startswith("┌─┐⌂")
    assert rows[2] == " " * COLUMNS  # (00H, as RAM starts, is a space)


def test_the_character_set():
    assert len(GRAPHICS) == 32 and len(set(GRAPHICS)) == 32
    assert [glyph(code) for code in (0x00, 0x11, 0x0F, 0x12, 0x41, 0x41 | 0x80, 0x7F)] == [
        " ", "╔", "═", "╗", "A", "A", "⌂"]


# --- The OS's screen driver ----------------------------------------------------------


def test_boot_clears_the_screen_and_shows_the_banner():
    machine = Computer(ROM)
    machine.bus.memory[SCREEN_START:SCREEN_START + 100] = b"x" * 100  # what RAM held before
    run(machine)
    assert screen_text(machine)[:3] == ["8080 OS v0.7", "Type HELP for a list of commands.", ">"]
    assert cursor(machine) == (2, 2)
    assert machine.bus.screen.mouse.pointer


def test_putchar_keeps_every_register_and_mirrors_to_the_console():
    machine = call("PUTCHAR", A=ord("Q") | 0x80, BC=0x1122, DE=0x3344, HL=0x5566)
    assert machine.bus.memory[SCREEN_START] == ord("Q") | 0x80  # inverse on the screen
    assert machine.console.text == "Q"                          # plain on the console
    regs = machine.cpu.datapath.regs
    assert (machine.cpu.datapath.a, regs.read16("BC"), regs.read16("DE"), regs.read16("HL")) == (
        ord("Q") | 0x80, 0x1122, 0x3344, 0x5566)


def test_long_lines_wrap_and_the_screen_scrolls():
    machine = Computer(ROM)
    run(machine)
    for n in range(30):  # 30 lines of SUM output: more than the screen holds
        type_line(machine, f"sum {n + 1}")
    rows = screen_text(machine)
    assert rows[-1] == ">"
    assert rows[-2] == "Sum of 1 to 30 = 465"
    assert not any("v0.7" in row for row in rows)  # the banner has scrolled off the top


def test_text_wraps_at_80_columns():
    text = "".join(chr(ord("A") + i % 26) for i in range(100))
    machine = Computer(ROM)
    machine.bus.memory[0x3000:0x3000 + 101] = text.encode() + b"\0"
    machine.cpu.datapath.regs.write16("HL", 0x3000)
    machine.cpu.datapath.regs.write16("PC", PROGRAM.symbols["PUTS"])
    machine.cpu.datapath.regs.write16("SP", 0xFF00)
    machine.bus.memory[0xFF00:0xFF02] = b"\x00\xF0"  # return to F000H...
    machine.bus.memory[0xF000] = 0x76                # ...where a HLT waits
    machine.run(max_cycles=1_000_000)
    rows = screen_text(machine)
    assert rows[0] == text[:80] and rows[1] == text[80:]
    assert cursor(machine) == (1, 20)


def test_backspace_and_carriage_return_on_the_screen():
    machine = boot(None)
    run(machine, b"ab\x08\x08xy")  # typed, rubbed out, typed again: no Enter yet
    assert screen_text(machine)[2] == "> xy"
    assert cursor(machine) == (2, 4)


def test_cls_and_gotoxy():
    machine = Computer(ROM)
    run(machine)
    # CALL 005EH (CLS) / LXI H,0A05H / CALL 0061H (GOTOXY) / MVI A,'*' / CALL 0040H / RET
    machine.bus.load(0x2100, bytes([0xCD, 0x5E, 0x00, 0x21, 0x05, 0x0A, 0xCD, 0x61, 0x00,
                                    0x3E, 0x2A, 0xCD, 0x40, 0x00, 0xC9]))
    run(machine, b"go 2100\r")
    rows = screen_text(machine)
    assert rows[10] == "     *"  # row 10, column 5
    assert rows[11] == ">"


# --- The mouse in the OS -------------------------------------------------------------


@pytest.fixture
def at_prompt() -> Computer:
    machine = Computer(ROM)
    run(machine)
    return machine


def test_mouse_reports_where_it_is(at_prompt):
    at_prompt.bus.screen.mouse.move(33, 12)
    at_prompt.bus.screen.mouse.set_buttons(BUTTON_RIGHT)
    # CALL 0058H (MOUSE) / SHLD 3000H / STA 3002H / RET
    at_prompt.bus.load(0x2100, bytes([0xCD, 0x58, 0x00, 0x22, 0x00, 0x30, 0x32, 0x02, 0x30, 0xC9]))
    run(at_prompt, b"go 2100\r")
    assert bytes(at_prompt.bus.memory[0x3000:0x3003]) == bytes([33, 12, BUTTON_RIGHT])


def test_click_is_remembered_once(at_prompt):
    # CALL 005BH (CLICK) / SHLD 3000H / STA 3002H / RET: run it twice
    at_prompt.bus.load(0x2100, bytes([0xCD, 0x5B, 0x00, 0x22, 0x00, 0x30, 0x32, 0x02, 0x30, 0xC9]))
    at_prompt.bus.screen.mouse.click(7, 9)  # over before the CPU even looks: still seen
    run(at_prompt)
    run(at_prompt, b"go 2100\r")
    assert bytes(at_prompt.bus.memory[0x3000:0x3003]) == bytes([7, 9, 1])
    at_prompt.bus.memory[0x3002] = 0xEE
    run(at_prompt, b"go 2100\r")
    assert at_prompt.bus.memory[0x3002] == 0  # Z: no click any more


def test_right_clicks_are_not_clicks(at_prompt):
    at_prompt.bus.load(0x2100, bytes([0xCD, 0x5B, 0x00, 0x32, 0x02, 0x30, 0xC9]))
    at_prompt.bus.screen.mouse.click(7, 9, BUTTON_RIGHT)
    run(at_prompt)
    run(at_prompt, b"go 2100\r")
    assert at_prompt.bus.memory[0x3002] == 0


# --- FILES ---------------------------------------------------------------------------

NAMES = [e.name for e in FileSystem(starter_image()).entries()]
PROGRAM_PICTURE = ["╔══════╗", "║  ►   ║", "╚══════╝"]
DOCUMENT_PICTURE = ["┌──────┐", "│ ════ │", "└──────┘"]


@pytest.fixture
def files() -> Computer:
    machine = boot(starter_image())
    run(machine, b"files\r")
    return machine


def cell(i: int) -> tuple[int, int]:
    """Icon number i: the first column of its 13, and its top row."""
    return 1 + 13 * (i % 6), 2 + 5 * (i // 6)


def click(machine: Computer, column: int, row: int) -> None:
    machine.bus.screen.mouse.click(column, row)
    run(machine)


def click_icon(machine: Computer, name: str) -> None:
    column, top = cell(NAMES.index(name))
    click(machine, column + 5, top + 1)  # the middle of its picture


def chosen(machine: Computer) -> list[str]:
    """The files whose names are in inverse video."""
    rows = Screen.rows(machine.bus.memory)
    found = []
    for i, name in enumerate(NAMES):
        column, top = cell(i)
        if any(byte & 0x80 for byte in rows[top + 3][column:column + 13]):
            found.append(name)
    return found


def test_files_shows_every_file_as_an_icon(files):
    rows = screen_text(files)
    assert rows[0].startswith(" 8080 OS  -  Files") and rows[0].endswith("[ Exit ]")
    assert all(b & 0x80 for b in Screen.rows(files.bus.memory)[0])  # an inverse title bar
    for i, name in enumerate(NAMES):
        column, top = cell(i)
        picture = [rows[top + r][column + 2:column + 10] for r in range(3)]
        assert picture == (PROGRAM_PICTURE if name.endswith(".COM") else DOCUMENT_PICTURE), name
        assert rows[top + 3][column:column + 13].strip() == name
    assert rows[24].startswith(" Click a file")


def test_the_arrow_keys_choose_a_file(files):
    assert len(NAMES) == 15  # three rows: 6, 6 and 3 icons
    assert chosen(files) == [NAMES[0]]
    run(files, bytes([KEY_RIGHT, KEY_RIGHT, KEY_DOWN]))  # 6 icons to a row
    assert chosen(files) == [NAMES[8]]
    run(files, bytes([KEY_DOWN]))  # the last row has only 3 icons: this is the one below it
    assert chosen(files) == [NAMES[14]] == [NAMES[-1]]
    run(files, bytes([KEY_DOWN, KEY_RIGHT]))  # no file below the last one, or to its right
    assert chosen(files) == [NAMES[-1]]
    run(files, bytes([KEY_LEFT, KEY_LEFT, KEY_LEFT, KEY_DOWN]))  # three to the left (11): none below
    assert chosen(files) == [NAMES[11]]
    run(files, bytes([KEY_UP, KEY_UP]))  # 5, and not past the top
    assert chosen(files) == [NAMES[5]]
    run(files, bytes([KEY_LEFT] * 6 + [KEY_UP]))  # and not past the start
    assert chosen(files) == [NAMES[0]]


def test_clicking_a_program_runs_it(files):
    click_icon(files, "HI.COM")
    rows = screen_text(files)
    assert rows[0] == "Hi! I was loaded from the disk."
    assert rows[1] == "Press a key or click to go back to the files."
    click(files, 0, 0)  # back to the icons...
    assert screen_text(files)[0].endswith("[ Exit ]")
    assert chosen(files) == ["HI.COM"]  # ...with the one opened last chosen


def test_enter_opens_the_chosen_file(files):
    run(files, bytes([KEY_RIGHT] * NAMES.index("HI.COM")) + b"\r")
    assert screen_text(files)[0] == "Hi! I was loaded from the disk."


def test_clicking_a_document_opens_it_in_edit(files):
    click_icon(files, "README.TXT")
    rows = screen_text(files)
    assert rows[0].strip() == "EDIT  README.TXT"
    assert rows[1] == "Welcome to 8080 OS!"
    run(files, b"\x1b")  # leave EDIT: straight back to the icons
    assert screen_text(files)[0].endswith("[ Exit ]")


def test_without_edit_a_document_is_shown():
    machine = boot(with_files(NOTES_TXT=b"some notes\r\n"))
    run(machine, b"files\r")
    column, top = cell(0)
    click(machine, column + 5, top + 1)
    assert screen_text(machine)[:2] == ["some notes", "Press a key or click to go back to the files."]
    run(machine, b" ")  # a key goes back too
    assert screen_text(machine)[5].strip() == "NOTES.TXT"


def test_clicks_where_there_is_no_icon_do_nothing(files):
    before = screen_text(files)
    empty = cell(len(NAMES))  # where the next icon would be
    for column, row in ((10, 0), (10, 1), (10, 6), (0, 3), (79, 3), (10, 23), (10, 24),
                        (empty[0] + 5, empty[1] + 1)):
        click(files, column, row)
    assert screen_text(files) == before


@pytest.mark.parametrize("leave", ["click", "esc"])
def test_leaving_files(files, leave):
    if leave == "click":
        click(files, 75, 0)  # [ Exit ]
    else:
        run(files, b"\x1b")
    assert screen_text(files)[0] == ">"
    assert type_line(files, "sum 2") == "Sum of 1 to 2 = 3\n"  # the shell is back


def test_files_without_a_disk():
    machine = boot(None)
    assert type_line(machine, "files") == "Disk error (is there a disk?)\n"
