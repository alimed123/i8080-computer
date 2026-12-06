"""A simple disk: 256-byte sectors, reached through I/O ports.

    port 10H  OUT  sector number, low byte    (selecting a sector also resets the buffer pointer)
    port 11H  OUT  sector number, high byte
    port 12H  OUT  command: 01H = read the sector into the buffer, 02H = write the buffer to it
              IN   status: bit 0 = the last command failed, bit 7 = busy; never FFH
    port 13H  IN/OUT  the buffer, one byte at a time (the pointer moves on by one each time)
    port 14H  IN   the disk's size in sectors, low byte
    port 15H  IN   the disk's size in sectors, high byte

    Reading a sector:  OUT 10H, OUT 11H, OUT 12H with 01H, then IN 13H 256 times.
    Writing a sector:  OUT 10H, OUT 11H, OUT 13H 256 times, then OUT 12H with 02H.

The controller has its own 256-byte buffer, like real disk controllers. Here a command
finishes at once, so busy is always 0. On real hardware (an SD card on the FPGA) the OS
must wait while busy is 1, so the OS checks it anyway. With no disk controller at all,
nothing drives the bus and the status port reads FFH.

The disk is either in memory (for tests) or an image file on the PC. A file-backed disk
reads and writes the file directly, so changes made to the file by a PC tool show up at once.
"""

from pathlib import Path

SECTOR_SIZE = 256
MAX_SECTORS = 0xFFFF
DEFAULT_SECTORS = 1024  # 256 KB

DISK_SECTOR_LOW = 0x10
DISK_SECTOR_HIGH = 0x11
DISK_COMMAND = 0x12     # OUT: command, IN: status
DISK_DATA = 0x13
DISK_SIZE_LOW = 0x14
DISK_SIZE_HIGH = 0x15
DISK_PORTS = range(DISK_SECTOR_LOW, DISK_SIZE_HIGH + 1)

COMMAND_READ = 0x01
COMMAND_WRITE = 0x02
STATUS_ERROR = 0x01
UNMAPPED = 0xFF


class Disk:
    def __init__(self, sectors: int = DEFAULT_SECTORS, path: Path | None = None) -> None:
        if not 0 < sectors <= MAX_SECTORS:
            raise ValueError(f"a disk has 1 to {MAX_SECTORS} sectors, not {sectors}")
        self.sectors = sectors
        self.path = path
        self.data = None if path else bytearray(sectors * SECTOR_SIZE)
        self.buffer = bytearray(SECTOR_SIZE)
        self.pointer = 0
        self.sector = 0
        self.error = False

    @classmethod
    def open(cls, path: Path) -> "Disk":
        """A disk backed by an existing image file."""
        size = path.stat().st_size
        if size == 0 or size % SECTOR_SIZE:
            raise ValueError(f"{path}: a disk image is a whole number of {SECTOR_SIZE}-byte sectors")
        return cls(size // SECTOR_SIZE, path)

    # --- What the CPU sees -----------------------------------------------------------

    def read(self, port: int) -> int:
        if port == DISK_COMMAND:  # the status
            return STATUS_ERROR if self.error else 0x00
        if port == DISK_DATA:
            value = self.buffer[self.pointer]
            self.pointer = (self.pointer + 1) % SECTOR_SIZE
            return value
        if port == DISK_SIZE_LOW:
            return self.sectors & 0xFF
        if port == DISK_SIZE_HIGH:
            return self.sectors >> 8
        return UNMAPPED  # the sector number ports can only be written

    def write(self, port: int, value: int) -> None:
        if port == DISK_SECTOR_LOW:
            self.sector = (self.sector & 0xFF00) | value
            self.pointer = 0
        elif port == DISK_SECTOR_HIGH:
            self.sector = (self.sector & 0x00FF) | value << 8
            self.pointer = 0
        elif port == DISK_COMMAND:
            self._command(value)
        elif port == DISK_DATA:
            self.buffer[self.pointer] = value
            self.pointer = (self.pointer + 1) % SECTOR_SIZE

    def _command(self, command: int) -> None:
        self.pointer = 0
        self.error = self.sector >= self.sectors or command not in (COMMAND_READ, COMMAND_WRITE)
        if self.error:
            return
        if command == COMMAND_READ:
            self.buffer[:] = self.read_sector(self.sector)
        else:
            self.write_sector(self.sector, bytes(self.buffer))

    # --- Whole sectors, for the tools and tests --------------------------------------

    def read_sector(self, sector: int) -> bytes:
        offset = sector * SECTOR_SIZE
        if self.data is not None:
            return bytes(self.data[offset:offset + SECTOR_SIZE])
        assert self.path is not None
        with self.path.open("rb") as file:
            file.seek(offset)
            return file.read(SECTOR_SIZE).ljust(SECTOR_SIZE, b"\0")

    def write_sector(self, sector: int, data: bytes) -> None:
        offset = sector * SECTOR_SIZE
        if self.data is not None:
            self.data[offset:offset + SECTOR_SIZE] = data
            return
        assert self.path is not None
        with self.path.open("r+b") as file:
            file.seek(offset)
            file.write(data)

    def image(self) -> bytes:
        """The whole disk."""
        if self.data is not None:
            return bytes(self.data)
        assert self.path is not None
        return self.path.read_bytes()
