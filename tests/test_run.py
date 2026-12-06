"""Running programs from the disk: RUN name, or just the program's name."""

import pytest

from fs8080 import FileSystem
from fs8080.starter import starter_image
from test_files import boot, disk_image, with_files
from test_shell import type_line

PROGMAX = 0xE000 - 0x2100  # programs must fit between 2100H and video memory


@pytest.fixture
def starter():
    return boot(starter_image())


@pytest.mark.parametrize("command", ["hi", "run hi", "run hi.com", "HI", "  hi  "])
def test_ways_to_run_a_program(starter, command):
    assert type_line(starter, command) == "Hi! I was loaded from the disk.\n"


def test_programs_are_loaded_at_2100(starter):
    type_line(starter, "hi")
    hi = FileSystem(starter_image()).read("HI.COM")
    assert bytes(starter.bus.memory[0x2100:0x2100 + len(hi)]) == hi


@pytest.mark.parametrize(("command", "shown"), [
    ("echo hello there", "HELLO THERE\n"),
    ("echo    lots   of space", "LOTS   OF SPACE\n"),  # spaces before the arguments are skipped
    ("run echo abc", "ABC\n"),
    ("echo", ""),                                      # no arguments: an empty string
])
def test_programs_get_their_arguments_in_de(starter, command, shown):
    assert type_line(starter, command) == shown


def test_a_program_that_ends_its_own_line_gets_no_blank_line():
    # MVI A,'X' / CALL 0040H (PUTCHAR) / CALL 0049H (NEWLINE) / RET
    machine = boot(with_files(NL_COM=bytes([0x3E, 0x58, 0xCD, 0x40, 0x00, 0xCD, 0x49, 0x00, 0xC9])))
    assert type_line(machine, "nl") == "X\n"


@pytest.mark.parametrize("word", ["nope", "a*b", "readme.txt", "hi.asm"])
def test_unknown_command_with_a_disk(starter, word):
    # README.TXT and HI.ASM are on the disk, but they are not programs: never run them.
    before = disk_image(starter)
    starter.bus.memory[0x2100] = 0xAA
    assert type_line(starter, word) == f"Unknown command: {word.upper()} (type HELP)\n"
    assert starter.bus.memory[0x2100] == 0xAA  # nothing was loaded
    assert disk_image(starter) == before


@pytest.mark.parametrize("image", [None, bytes(64 * 256)], ids=["no disk", "not formatted"])
def test_unknown_command_without_a_usable_disk(image):
    # The shell only looks quietly for a program: no disk errors for a typing mistake.
    assert type_line(boot(image), "hi") == "Unknown command: HI (type HELP)\n"


@pytest.mark.parametrize(("command", "message"), [
    ("run", "Bad file name (use NAME or NAME.EXT)"),
    ("run nope", "No such file"),
    ("run a*b", "Bad file name (use NAME or NAME.EXT)"),
    ("run readme.txt", "Only .COM files can be run"),
    ("run hi.asm", "Only .COM files can be run"),
])
def test_run_errors(starter, command, message):
    assert type_line(starter, command) == message + "\n"


def test_run_errors_without_a_disk():
    assert type_line(boot(None), "run hi") == "Disk error (is there a disk?)\n"


def test_a_program_too_big_for_memory_is_not_loaded():
    machine = boot(with_files(sectors=256, BIG_COM=bytes(PROGMAX + 1)))
    machine.bus.memory[0x2100] = 0xAA
    assert type_line(machine, "big") == "Program too big (it must fit in 2100-DFFF)\n"
    assert machine.bus.memory[0x2100] == 0xAA  # nothing was loaded
