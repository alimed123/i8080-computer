"""The file system calls for programs (os8080/filecalls.asm): FLOAD, FSAVE, FDEL, FDIR,
and ERRMSG for the error numbers they return.

Each call is made on its own (test_boot.call), on a disk made by the Python file system,
and what it writes is checked against what fs8080 writes.
"""

import pytest

from cpu8080.computer import Computer
from cpu8080.disk import Disk
from fs8080 import FileSystem
from fs8080.filesystem import DATA_START, ENTRIES
from fs8080.starter import starter_image
from test_boot import ROM, SYMBOLS, TEXT, call, carry, pairs
from test_files import with_files

DATA = 0x4000  # where the tests put file data
NAMES = 0x5000  # where FDIR writes names

# Programs depend on these numbers: they never change.
ERRORS = {"E_DISK": 1, "E_NOTFS": 2, "E_NOFILE": 3, "E_NAME": 4, "E_FULL": 5,
          "E_DIRFULL": 6, "E_TOOBIG": 7, "E_NOTCOM": 8, "E_PROGBIG": 9}
MESSAGES = ["Disk error (is there a disk?)", "The disk is not formatted (use FORMAT)",
            "No such file", "Bad file name (use NAME or NAME.EXT)", "The disk is full",
            "The directory is full (64 files)", "The file does not fit in the memory given for it",
            "Only .COM files can be run", "Program too big (it must fit in 2100-DFFF)"]


# Disks for the error tests, by name (the bytes would make unreadable test names).
DISKS = {"files": with_files(NOTES_TXT=b"x"), "no disk": None, "unformatted": bytes(64 * 256)}


def make_disk(image: bytes | None) -> Disk | None:
    if image is None:
        return None
    disk = Disk(sectors=len(image) // 256)
    assert disk.data is not None
    disk.data[:] = image
    return disk


def file_call(routine: str, name: str, image: bytes | None, **kwargs) -> Computer:
    """Make a file call with HL pointing to `name` (as text, at TEXT)."""
    machine = call(f"SYS_{routine}", text=name, disk=make_disk(image), HL=TEXT,
                   max_cycles=5_000_000, **kwargs)
    assert machine.console.text == ""                  # file calls never print...
    assert machine.bus.memory[SYMBOLS["QUIET"]] == 0   # ...but the shell's messages are on again
    return machine


def image_of(machine: Computer) -> bytes:
    assert machine.bus.disk is not None
    return machine.bus.disk.image()


def failed_with(machine: Computer, error: str) -> bool:
    return carry(machine) and machine.cpu.datapath.a == ERRORS[error]


def test_error_numbers():
    assert {name: SYMBOLS[name] for name in ERRORS} == ERRORS


# --- FLOAD ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["NOTES.TXT", "notes.txt", "Notes.Txt", "  notes.txt "])
def test_fload_loads_a_file(name):
    machine = file_call("FLOAD", name, with_files(NOTES_TXT=b"hello"), DE=DATA, BC=100)
    assert not carry(machine)
    assert pairs(machine) == (100, DATA, 5)  # BC, DE kept; HL = the length
    assert bytes(machine.bus.memory[DATA:DATA + 6]) == b"hello\0"  # just the file


def test_fload_a_file_of_many_sectors():
    data = bytes(range(256)) * 10 + b"end"
    machine = file_call("FLOAD", "big.bin", with_files(BIG_BIN=data), DE=DATA, BC=len(data))
    assert not carry(machine) and pairs(machine)[2] == len(data)
    assert bytes(machine.bus.memory[DATA:DATA + len(data)]) == data


def test_fload_only_loads_what_fits():
    image = with_files(NOTES_TXT=b"hello")
    machine = file_call("FLOAD", "notes.txt", image, DE=DATA, BC=4)
    assert failed_with(machine, "E_TOOBIG")
    assert machine.bus.memory[DATA] == 0  # nothing was loaded
    assert pairs(machine)[:2] == (4, DATA)
    assert not carry(file_call("FLOAD", "notes.txt", image, DE=DATA, BC=5))  # just fits


def test_fload_an_empty_file():
    machine = file_call("FLOAD", "empty", with_files(EMPTY=b""), DE=DATA, BC=0)
    assert not carry(machine) and pairs(machine)[2] == 0


@pytest.mark.parametrize(("name", "disk", "error"), [
    ("nope.txt", "files", "E_NOFILE"),
    ("a*b", "files", "E_NAME"),
    ("", "files", "E_NAME"),
    ("toolongname", "files", "E_NAME"),
    ("notes.text", "files", "E_NAME"),
    ("notes.txt", "no disk", "E_DISK"),
    ("notes.txt", "unformatted", "E_NOTFS"),
])
def test_fload_errors(name, disk, error):
    assert failed_with(file_call("FLOAD", name, DISKS[disk], DE=DATA, BC=100), error)


# --- FSAVE ---------------------------------------------------------------------------


@pytest.mark.parametrize("data", [b"", b"x", bytes(range(256)), bytes(range(256)) * 3 + b"!"],
                         ids=["empty", "1 byte", "1 sector", "4 sectors"])
def test_fsave_writes_what_python_would(data):
    image = with_files(A=b"a" * 300, B=b"b")
    machine = file_call("FSAVE", "new.dat", image, ram={DATA: data}, DE=DATA, BC=len(data))
    assert not carry(machine)
    assert pairs(machine) == (len(data), DATA, TEXT)  # BC, DE, HL kept
    expected = FileSystem(image)
    expected.write("NEW.DAT", data)
    assert image_of(machine) == expected.image()


def test_fsave_replaces_a_file():
    image = with_files(A=b"a", NOTES_TXT=b"old notes", Z=b"z")
    machine = file_call("FSAVE", "Notes.txt", image, ram={DATA: b"new"}, DE=DATA, BC=3)
    expected = FileSystem(image)
    expected.write("NOTES.TXT", b"new")
    assert not carry(machine) and image_of(machine) == expected.image()


def test_fsave_disk_full_changes_nothing():
    image = with_files(sectors=DATA_START + 2, A=b"a")  # one sector left
    machine = file_call("FSAVE", "b", image, DE=DATA, BC=300)
    assert failed_with(machine, "E_FULL") and image_of(machine) == image


def test_fsave_directory_full_changes_nothing():
    fs = FileSystem.blank(64)
    for i in range(ENTRIES):
        fs.write(f"F{i}", b"")
    machine = file_call("FSAVE", "more", fs.image(), DE=DATA, BC=1)
    assert failed_with(machine, "E_DIRFULL") and image_of(machine) == fs.image()


@pytest.mark.parametrize(("name", "disk", "error"), [
    ("a.b.c", "files", "E_NAME"),
    ("x", "no disk", "E_DISK"),
    ("x", "unformatted", "E_NOTFS"),
])
def test_fsave_errors(name, disk, error):
    machine = file_call("FSAVE", name, DISKS[disk], DE=DATA, BC=1)
    assert failed_with(machine, error)
    assert pairs(machine) == (1, DATA, TEXT)


# --- FDEL ----------------------------------------------------------------------------


def test_fdel_deletes_a_file():
    image = with_files(A=b"a", B=b"b")
    machine = file_call("FDEL", "a", image, BC=0x1234, DE=0x5678)
    expected = FileSystem(image)
    expected.delete("A")
    assert not carry(machine) and image_of(machine) == expected.image()
    assert pairs(machine) == (0x1234, 0x5678, TEXT)


def test_fdel_no_such_file():
    image = with_files(A=b"a")
    machine = file_call("FDEL", "b", image)
    assert failed_with(machine, "E_NOFILE") and image_of(machine) == image


# --- FDIR ----------------------------------------------------------------------------


def list_files(image: bytes | None) -> tuple[list[tuple[str, int]], int]:
    """Call FDIR until it says there are no more: the files it gave, and its last A."""
    files: list[tuple[str, int]] = []
    machine = Computer(ROM, disk=make_disk(image))  # one machine: FDIR keeps the directory in RAM
    entry = 0
    for _ in range(ENTRIES + 1):
        call("SYS_FDIR", machine=machine, A=entry, DE=NAMES, BC=0x1234)
        assert machine.console.text == ""
        assert pairs(machine)[:2] == (0x1234, NAMES)
        if carry(machine):
            return files, machine.cpu.datapath.a
        name = bytes(machine.bus.memory[NAMES:NAMES + 13]).split(b"\0")[0].decode()
        files.append((name, pairs(machine)[2]))
        entry = machine.cpu.datapath.a
        assert 0 < entry <= ENTRIES
    raise AssertionError("FDIR never said there were no more files")


def test_fdir_lists_every_file():
    fs = FileSystem(starter_image())
    fs.delete("HI.ASM")  # leave a gap in the directory
    fs.write("NOTYPE", b"12")
    files, end = list_files(fs.image())
    assert files == [(e.name, e.length) for e in fs.entries()]
    assert end == 0


def test_fdir_on_an_empty_disk_and_a_full_directory():
    assert list_files(with_files()) == ([], 0)
    fs = FileSystem.blank(128)
    for i in range(ENTRIES):
        fs.write(f"FILE{i}.TXT", bytes(i))
    files, end = list_files(fs.image())
    assert files == [(f"FILE{i}.TXT", i) for i in range(ENTRIES)] and end == 0


@pytest.mark.parametrize(("disk", "error"), [("no disk", "E_DISK"), ("unformatted", "E_NOTFS")])
def test_fdir_errors(disk, error):
    assert list_files(DISKS[disk]) == ([], ERRORS[error])


# --- ERRMSG --------------------------------------------------------------------------


def message(machine: Computer) -> str:
    hl = pairs(machine)[2]
    return bytes(machine.bus.memory[hl:hl + 80]).split(b"\0")[0].decode()


@pytest.mark.parametrize("number", range(1, len(MESSAGES) + 1))
def test_errmsg(number):
    machine = call("SYS_ERRMSG", A=number, BC=0x1234, DE=0x5678)
    assert message(machine) == MESSAGES[number - 1]
    assert pairs(machine)[:2] == (0x1234, 0x5678) and machine.cpu.datapath.a == number


@pytest.mark.parametrize("number", [0, len(MESSAGES) + 1, 255])
def test_errmsg_for_a_number_it_does_not_know(number):
    assert message(call("SYS_ERRMSG", A=number)) == "Error"
