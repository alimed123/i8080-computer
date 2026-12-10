"""The Python file system (fs8080): the reference the 8080 version is checked against."""

import pytest

from asm8080 import assemble
from fs8080 import FileSystem, FileSystemError, directory_name
from fs8080.__main__ import main as fs_main
from fs8080.filesystem import DATA_START, ENTRIES
from fs8080.starter import FILES, ensure_disk, starter_files, starter_image


def test_format_writes_the_header_and_an_empty_directory():
    image = FileSystem.blank(64).image()
    assert len(image) == 64 * 256
    assert image[:9] == b"8080FS\x01\x40\x00"
    assert image[9:5 * 256] == bytes(5 * 256 - 9)


def test_format_keeps_old_file_data():
    fs = FileSystem.blank(16)
    fs.write("A", b"x" * 300)
    image = FileSystem.format(fs.image())
    assert FileSystem(image).entries() == []
    assert image[5 * 256:5 * 256 + 3] == b"xxx"


@pytest.mark.parametrize(("name", "stored"), [
    ("a", b"A          "), ("hello.txt", b"HELLO   TXT"), ("ABCDEFGH.XYZ", b"ABCDEFGHXYZ"),
    ("my-fil_1.c", b"MY-FIL_1C  "),
])
def test_good_names(name, stored):
    assert directory_name(name) == stored


@pytest.mark.parametrize("name", ["", ".TXT", "A.", "ABCDEFGHI", "A.TEXT", "A.B.C", "A B", "A*", "A?"])
def test_bad_names(name):
    with pytest.raises(FileSystemError, match="bad file name"):
        directory_name(name)


def test_write_read_delete():
    fs = FileSystem.blank(32)
    entry = fs.write("hello.txt", b"Hello")
    assert (entry.slot, entry.name, entry.start, entry.length) == (0, "HELLO.TXT", DATA_START, 5)
    assert fs.read("HELLO.TXT") == b"Hello"
    fs.delete("hello.txt")
    assert fs.entries() == []
    with pytest.raises(FileSystemError, match="no such file"):
        fs.read("hello.txt")


def test_last_sector_is_padded_with_zeros():
    fs = FileSystem.blank(32)
    fs.write("A", b"\xFF" * 300)
    sector = fs.image()[6 * 256:7 * 256]
    assert sector == b"\xFF" * 44 + bytes(212)


def test_saving_again_replaces_the_file():
    fs = FileSystem.blank(32)
    fs.write("A", b"old")
    fs.write("A", b"new!")
    assert [(e.name, e.length) for e in fs.entries()] == [("A", 4)]
    assert fs.read("A") == b"new!"


def test_first_fit_fills_gaps():
    fs = FileSystem.blank(32)
    fs.write("A", bytes(512))   # sectors 5-6
    fs.write("B", bytes(256))   # sector 7
    fs.write("C", bytes(512))   # sectors 8-9
    fs.delete("B")
    assert fs.write("D", bytes(100)).start == 7      # fits in B's gap
    assert fs.write("E", bytes(300)).start == 10     # 2 sectors do not fit in any gap
    fs.delete("A")
    assert fs.write("F", bytes(512)).start == 5      # A's gap
    assert fs.write("G", b"").start == DATA_START    # no sectors needed at all


def test_new_files_take_the_first_free_slot():
    fs = FileSystem.blank(32)
    for name in "ABC":
        fs.write(name, b"x")
    fs.delete("A")
    assert fs.write("D", b"y").slot == 0


def test_disk_full():
    fs = FileSystem.blank(DATA_START + 2)
    fs.write("A", bytes(512))
    with pytest.raises(FileSystemError, match="disk is full"):
        fs.write("B", b"x")
    fs.write("C", b"")  # an empty file needs no sectors, so it still fits


def test_directory_full():
    fs = FileSystem.blank(32)
    for i in range(ENTRIES):
        fs.write(f"F{i}", b"")
    with pytest.raises(FileSystemError, match="directory is full"):
        fs.write("ONE-MORE", b"")


def test_rejects_unformatted_disks():
    with pytest.raises(FileSystemError, match="not formatted"):
        FileSystem(bytes(32 * 256))


def test_free_sectors():
    fs = FileSystem.blank(32)
    fs.write("A", bytes(300))
    assert fs.free_sectors() == 32 - DATA_START - 2


def test_starter_disk():
    fs = FileSystem(starter_image())
    assert [e.name for e in fs.entries()] == [
        "README.TXT", "CLOCK.ASM", "CLOCK.COM", "ECHO.ASM", "ECHO.COM", "EDIT.ASM", "EDIT.COM",
        "GUESS.ASM", "GUESS.COM", "HI.ASM", "HI.COM", "LIFE.ASM", "LIFE.COM", "PRIMES.ASM", "PRIMES.COM"]
    assert fs.read("README.TXT") == (FILES / "README.TXT").read_bytes()
    for name in ("CLOCK", "ECHO", "EDIT", "GUESS", "HI", "LIFE", "PRIMES"):
        program = assemble((FILES / f"{name}.ASM").read_text())
        assert program.image() == (0x2100, fs.read(f"{name}.COM"))


def test_ensure_disk_only_makes_a_missing_disk(tmp_path):
    path = tmp_path / "d.img"
    assert ensure_disk(path)
    path.write_bytes(b"mine")
    assert not ensure_disk(path)
    assert path.read_bytes() == b"mine"


def test_command_line(tmp_path, capsys):
    disk = tmp_path / "d.img"
    source = tmp_path / "note.txt"
    source.write_bytes(b"a note")
    assert fs_main([str(disk), "new", "40"]) == 0
    assert fs_main([str(disk), "put", str(source)]) == 0
    assert fs_main([str(disk), "dir"]) == 0
    assert "NOTE.TXT" in capsys.readouterr().out
    copy = tmp_path / "copy.txt"
    assert fs_main([str(disk), "get", "note.txt", str(copy)]) == 0
    assert copy.read_bytes() == b"a note"
    assert fs_main([str(disk), "del", "note.txt"]) == 0
    assert fs_main([str(disk), "get", "note.txt"]) == 1
    assert "no such file" in capsys.readouterr().err
    assert fs_main([str(disk), "format"]) == 0
    assert FileSystem(disk.read_bytes()).entries() == []


def test_command_line_starter_files(tmp_path):
    disk = tmp_path / "d.img"
    fs = FileSystem.blank(400)
    fs.write("MINE.TXT", b"my own")
    fs.write("HI.COM", b"an old HI")
    disk.write_bytes(fs.image())
    assert fs_main([str(disk), "starter"]) == 0
    fs = FileSystem(disk.read_bytes())
    assert fs.read("MINE.TXT") == b"my own"  # left as it was
    assert all(fs.read(name) == data for name, data in starter_files().items())
