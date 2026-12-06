"""The disk device (cpu8080/disk.py) and how the bus connects it."""

import pytest

from cpu8080.bus import Bus
from cpu8080.disk import (
    COMMAND_READ,
    COMMAND_WRITE,
    DISK_COMMAND,
    DISK_DATA,
    DISK_SECTOR_HIGH,
    DISK_SECTOR_LOW,
    DISK_SIZE_HIGH,
    DISK_SIZE_LOW,
    STATUS_ERROR,
    Disk,
)
from cpu8080.signals import BusCycle


def select(disk: Disk, sector: int) -> None:
    disk.write(DISK_SECTOR_LOW, sector & 0xFF)
    disk.write(DISK_SECTOR_HIGH, sector >> 8)


def write_sector(disk: Disk, sector: int, data: bytes) -> None:
    select(disk, sector)
    for byte in data:
        disk.write(DISK_DATA, byte)
    disk.write(DISK_COMMAND, COMMAND_WRITE)


def read_sector(disk: Disk, sector: int) -> bytes:
    select(disk, sector)
    disk.write(DISK_COMMAND, COMMAND_READ)
    return bytes(disk.read(DISK_DATA) for _ in range(256))


def test_write_then_read_a_sector():
    disk = Disk(sectors=8)
    write_sector(disk, 3, bytes(range(256)))
    assert disk.read(DISK_COMMAND) == 0
    assert disk.read_sector(3) == bytes(range(256))
    assert read_sector(disk, 3) == bytes(range(256))
    assert disk.read_sector(2) == bytes(256)  # nothing else changed


def test_sectors_above_255():
    disk = Disk(sectors=300)
    write_sector(disk, 0x12B, b"\xAA" * 256)
    assert disk.read_sector(0x12B) == b"\xAA" * 256


def test_selecting_a_sector_starts_the_buffer_again():
    disk = Disk(sectors=4)
    select(disk, 1)
    for byte in b"abc":
        disk.write(DISK_DATA, byte)
    select(disk, 1)                   # start over...
    disk.write(DISK_DATA, ord("X"))   # ...so this goes to byte 0
    disk.write(DISK_COMMAND, COMMAND_WRITE)
    assert disk.read_sector(1)[:3] == b"Xbc"


def test_bad_sector_or_command_sets_the_error_bit():
    disk = Disk(sectors=8)
    select(disk, 8)  # one past the end
    disk.write(DISK_COMMAND, COMMAND_READ)
    assert disk.read(DISK_COMMAND) == STATUS_ERROR
    select(disk, 0)
    disk.write(DISK_COMMAND, 0x7F)  # no such command
    assert disk.read(DISK_COMMAND) == STATUS_ERROR
    disk.write(DISK_COMMAND, COMMAND_READ)  # a good command clears it
    assert disk.read(DISK_COMMAND) == 0


def test_size_ports():
    disk = Disk(sectors=0x1234)
    assert (disk.read(DISK_SIZE_LOW), disk.read(DISK_SIZE_HIGH)) == (0x34, 0x12)


def test_status_never_reads_ffh():
    disk = Disk(sectors=1)
    select(disk, 5)
    disk.write(DISK_COMMAND, COMMAND_READ)
    assert disk.read(DISK_COMMAND) != 0xFF  # FFH means "no disk" to the OS


def test_file_backed_disk_reads_and_writes_the_file(tmp_path):
    path = tmp_path / "disk.img"
    path.write_bytes(bytes(4 * 256))
    disk = Disk.open(path)
    assert disk.sectors == 4
    write_sector(disk, 2, b"\x55" * 256)
    assert path.read_bytes()[512:768] == b"\x55" * 256
    image = bytearray(path.read_bytes())  # a PC tool changes the file...
    image[0:3] = b"PC!"
    path.write_bytes(image)
    assert read_sector(disk, 0)[:3] == b"PC!"  # ...and the disk sees it at once


@pytest.mark.parametrize("size", [0, 100, 257])
def test_open_rejects_images_that_are_not_whole_sectors(tmp_path, size):
    path = tmp_path / "bad.img"
    path.write_bytes(bytes(size))
    with pytest.raises(ValueError):
        Disk.open(path)


def test_bus_without_a_disk_reads_ffh():
    bus = Bus()
    assert bus.read(BusCycle.IO_READ, DISK_COMMAND) == 0xFF
    bus.write(BusCycle.IO_WRITE, DISK_DATA, 1)  # goes nowhere


def test_bus_sends_disk_ports_to_the_disk():
    disk = Disk(sectors=2)
    bus = Bus(disk=disk)
    for port, value in ((DISK_SECTOR_LOW, 1), (DISK_SECTOR_HIGH, 0), (DISK_DATA, 0x42)):
        bus.write(BusCycle.IO_WRITE, port, value)
    bus.write(BusCycle.IO_WRITE, DISK_COMMAND, COMMAND_WRITE)
    assert disk.read_sector(1)[0] == 0x42
    assert bus.read(BusCycle.IO_READ, DISK_SIZE_LOW) == 2
