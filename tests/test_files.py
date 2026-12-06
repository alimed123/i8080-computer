"""The OS's file commands (os8080/filecmds.asm, fs.asm), checked against fs8080.

The strongest check is the last test: the same random saves and deletes, done by the
8080 and by Python, must leave byte-for-byte identical disks after every single step.
"""

import os
import random
from pathlib import Path

import pytest

from cpu8080.computer import Computer, rom_from_file
from cpu8080.disk import Disk
from fs8080 import FileSystem, FileSystemError
from fs8080.filesystem import DATA_START, ENTRIES
from fs8080.starter import FILES, starter_image
from test_shell import type_line

ROM = rom_from_file(Path(__file__).parent.parent / "os8080" / "boot.asm")
DATA = 0x3000  # where the tests put bytes for SAVE


def boot(image: bytes | None) -> Computer:
    """Power on with a disk holding `image` (None: no disk), and wait at the prompt."""
    disk = None
    if image is not None:
        disk = Disk(sectors=len(image) // 256)
        assert disk.data is not None
        disk.data[:] = image
    machine = Computer(ROM, disk=disk)
    machine.run(max_cycles=1_000_000, until_idle=True)
    return machine


def disk_image(machine: Computer) -> bytes:
    assert machine.bus.disk is not None
    return machine.bus.disk.image()


def with_files(sectors: int = 64, **files: bytes) -> bytes:
    fs = FileSystem.blank(sectors)
    for name, data in files.items():
        fs.write(name.replace("_", "."), data)
    return fs.image()


@pytest.fixture
def starter() -> Computer:
    return boot(starter_image())


# --- Reading -----------------------------------------------------------------------


def test_dir_lists_names_and_sizes(starter):
    entries = FileSystem(starter_image()).entries()
    expected = [f"{e.name:<13}{e.length}" for e in entries] + [f"{len(entries)} file(s)"]
    assert type_line(starter, "dir").splitlines() == expected


def test_dir_of_an_empty_disk():
    assert type_line(boot(with_files()), "dir") == "0 file(s)\n"


def test_type_shows_a_text_file(starter):
    text = (FILES / "README.TXT").read_bytes().decode().replace("\r", "")
    assert type_line(starter, "type readme.txt") == text


@pytest.mark.parametrize(("content", "shown"), [
    (b"one\r\ntwo\r\n", "one\ntwo\n"),   # CR LF line ends
    (b"one\ntwo", "one\ntwo\n"),         # no line end at the end: the OS adds one
    (b"", ""),
    (b"x" * 600 + b"\n", "x" * 600 + "\n"),  # more than two sectors
])
def test_type_line_ends(content, shown):
    assert type_line(boot(with_files(T_TXT=content)), "type t.txt") == shown


def test_type_sends_exactly_one_cr_lf_per_line():
    # type_line() hides CRs, so look at the raw bytes the OS printed.
    machine = boot(with_files(T_TXT=b"one\r\ntwo\nthree"))
    before = len(machine.console.output)
    type_line(machine, "type t.txt")
    printed = bytes(machine.console.output[before:])
    assert b"\r\none\r\ntwo\r\nthree\r\n> " in printed
    assert b"\r\r" not in printed


def test_load_and_run_a_program(starter):
    hi = FileSystem(starter_image()).read("HI.COM")
    assert type_line(starter, "load hi.com 2100") == f"Loaded {len(hi)} bytes\n"
    assert bytes(starter.bus.memory[0x2100:0x2100 + len(hi)]) == hi
    assert type_line(starter, "go 2100") == "Hi! I was loaded from the disk.\n"


def test_load_copies_only_the_file():
    data = bytes(range(256)) + bytes(range(44))  # 300 bytes: one sector and a bit
    machine = boot(with_files(F=data))
    machine.bus.memory[DATA:DATA + 512] = b"\xEE" * 512
    type_line(machine, f"load f {DATA:X}")
    assert bytes(machine.bus.memory[DATA:DATA + 300]) == data
    assert bytes(machine.bus.memory[DATA + 300:DATA + 512]) == b"\xEE" * 212  # untouched


# --- Writing -----------------------------------------------------------------------


def test_save_writes_what_python_would():
    data = bytes(random.Random(1).randrange(256) for _ in range(700))
    machine = boot(with_files(OLD=b"old"))
    machine.bus.memory[DATA:DATA + len(data)] = data
    assert type_line(machine, f"save data.bin {DATA:X} {len(data):X}") == "Saved 700 bytes\n"
    expected = FileSystem(with_files(OLD=b"old"))
    expected.write("DATA.BIN", data)
    assert disk_image(machine) == expected.image()


def test_save_replaces_a_file_and_can_save_nothing():
    machine = boot(with_files(A=b"first"))
    machine.bus.memory[DATA:DATA + 3] = b"new"
    type_line(machine, f"save a {DATA:X} 3")
    type_line(machine, f"save empty {DATA:X} 0")
    fs = FileSystem(disk_image(machine))
    assert [(e.name, e.length) for e in fs.entries()] == [("A", 3), ("EMPTY", 0)]
    assert fs.read("A") == b"new"


def test_del():
    machine = boot(with_files(A=b"a", B=b"b"))
    assert type_line(machine, "del a") == "Deleted\n"
    assert [e.name for e in FileSystem(disk_image(machine)).entries()] == ["B"]


def test_format_after_yes():
    old = bytes(40 * 256)  # never formatted
    machine = boot(old)
    machine.console.keys.extend(b"format\ry")
    machine.run(max_cycles=1_000_000, until_idle=True)
    assert "Erase everything on the disk? (Y/N) y\r\nDisk formatted\r\n" in machine.console.text
    assert disk_image(machine) == FileSystem.format(old)


def test_format_anything_but_yes_leaves_the_disk_alone(starter):
    before = disk_image(starter)
    starter.console.keys.extend(b"format\rn")
    starter.run(max_cycles=1_000_000, until_idle=True)
    assert starter.console.text.endswith("(Y/N) n\r\n> ")
    assert disk_image(starter) == before


# --- Problems ----------------------------------------------------------------------


@pytest.mark.parametrize(("command", "message"), [
    ("type nope", "No such file"),
    ("del nope", "No such file"),
    ("load nope 3000", "No such file"),
    ("load hi.com", "Expected a hex number"),
    ("save x", "Expected a hex number"),
    ("save x 3000", "Expected a hex number"),
    ("dir x", "Too much after the command"),
    ("type readme.txt x", "Too much after the command"),
    ("type", "Bad file name (use NAME or NAME.EXT)"),
    ("type a..b", "Bad file name (use NAME or NAME.EXT)"),
    ("type .txt", "Bad file name (use NAME or NAME.EXT)"),
    ("type abcdefghi", "Bad file name (use NAME or NAME.EXT)"),
    ("type a.", "Bad file name (use NAME or NAME.EXT)"),
    ("type a.bcde", "Bad file name (use NAME or NAME.EXT)"),
    ("save a*b 3000 1", "Bad file name (use NAME or NAME.EXT)"),
])
def test_command_errors(starter, command, message):
    before = disk_image(starter)
    assert type_line(starter, command) == message + "\n"
    assert disk_image(starter) == before


def test_no_disk():
    assert type_line(boot(None), "dir") == "Disk error (is there a disk?)\n"


def test_unformatted_disk():
    assert type_line(boot(bytes(64 * 256)), "dir") == "The disk is not formatted (use FORMAT)\n"


def test_disk_full_changes_nothing():
    machine = boot(with_files(sectors=DATA_START + 2, A=b"a"))  # one sector left
    before = disk_image(machine)
    assert type_line(machine, f"save b {DATA:X} 200") == "The disk is full\n"
    assert type_line(machine, f"save a {DATA:X} 300") == "The disk is full\n"  # not even replacing A
    assert disk_image(machine) == before


def test_directory_full_changes_nothing():
    fs = FileSystem.blank(64)
    for i in range(ENTRIES):
        fs.write(f"F{i}", b"")
    machine = boot(fs.image())
    assert type_line(machine, f"save more {DATA:X} 1") == "The directory is full (64 files)\n"
    assert disk_image(machine) == fs.image()


# --- The 8080 and Python agree ------------------------------------------------------


def test_the_8080_and_python_make_identical_disks():
    same_disks_after_random_steps(seed=8080, steps=12)


@pytest.mark.skipif(os.environ.get("CPU8080_SLOW_TESTS") != "1",
                    reason="takes a minute; set CPU8080_SLOW_TESTS=1 to run")
def test_the_8080_and_python_make_identical_disks_long():
    same_disks_after_random_steps(seed=1977, steps=100)


def same_disks_after_random_steps(seed: int, steps: int) -> None:
    rng = random.Random(seed)
    fs = FileSystem.blank(40)  # small, so gaps get reused and it fills up
    machine = boot(fs.image())
    names = ["A", "B.TXT", "C.BIN", "LONGNAME.X", "E", "F-1_2"]
    for step in range(steps):
        name = rng.choice(names)
        after = FileSystem(fs.image())
        if rng.random() < 0.35:
            command = f"del {name}"
            try:
                after.delete(name)
                expected = "Deleted\n"
            except FileSystemError:
                expected = "No such file\n"
        else:
            size = rng.choice([0, 1, 255, 256, 257, rng.randrange(1, 1500)])
            data = bytes(rng.randrange(256) for _ in range(size))
            machine.bus.memory[DATA:DATA + size] = data
            command = f"save {name} {DATA:X} {size:X}"
            try:
                after.write(name, data)
                expected = f"Saved {size} bytes\n"
            except FileSystemError:
                expected = "The disk is full\n"
        if expected.startswith(("Deleted", "Saved")):
            fs = after
        assert type_line(machine, command) == expected, f"step {step}: {command}"
        assert disk_image(machine) == fs.image(), f"step {step}: {command}"
