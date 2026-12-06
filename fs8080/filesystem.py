"""8080FS: the OS's file system, in Python.

The 8080 OS (os8080/fs.asm) has its own version in assembly. This one is the
reference the tests compare it with, and the PC tool for disk images (__main__.py).
Both must make exactly the same choices, so a disk changed by either looks the same.

Layout, in 256-byte sectors:

    sector 0      header: "8080FS", version 1, the disk's size in sectors (2 bytes)
    sectors 1-4   the directory: 64 entries of 16 bytes
    sector 5 on   file data; each file is one continuous run of sectors

A directory entry (16 bytes; all zeros when free):

    0-7    name, upper case, padded with spaces
    8-10   type (the part after the dot), padded with spaces
    11     flags: 01H = in use
    12-13  first sector (low byte first)
    14-15  length in bytes, 0 to 65535 (low byte first)

Names: 1 to 8 characters, then optionally a dot and 1 to 3 more ("HELLO.TXT").
Allowed characters: A-Z, 0-9, '-' and '_'. Lower case is turned into upper case.

Saving a file that already exists replaces it. A new file goes into the first free
directory entry, and into the first run of free sectors big enough for it ("first fit"):
start at sector 5, and whenever the candidate run overlaps a file, move to just after
that file and check all files again.
"""

from dataclasses import dataclass

from cpu8080.disk import SECTOR_SIZE

MAGIC = b"8080FS"
VERSION = 1
DIRECTORY_START = 1
DIRECTORY_SECTORS = 4
DATA_START = DIRECTORY_START + DIRECTORY_SECTORS
ENTRY_SIZE = 16
ENTRIES = DIRECTORY_SECTORS * SECTOR_SIZE // ENTRY_SIZE  # 64
FLAG_IN_USE = 0x01
NAME_CHARACTERS = set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_")
MAX_FILE_SIZE = 0xFFFF


class FileSystemError(Exception):
    pass


@dataclass(frozen=True)
class Entry:
    slot: int     # position in the directory, 0-63
    name: str     # "HELLO.TXT"
    start: int    # first sector
    length: int   # bytes

    @property
    def sectors(self) -> int:
        return sectors_for(self.length)


def sectors_for(length: int) -> int:
    return (length + SECTOR_SIZE - 1) // SECTOR_SIZE


def directory_name(name: str) -> bytes:
    """"hello.txt" -> b"HELLO   TXT" (11 bytes). Raises FileSystemError for a bad name."""
    base, dot, kind = name.upper().partition(".")
    if (not 1 <= len(base) <= 8 or len(kind) > 3 or (dot and not kind)
            or not set(base + kind) <= NAME_CHARACTERS):
        raise FileSystemError(f"bad file name: {name!r} (use NAME or NAME.EXT)")
    return (base.ljust(8) + kind.ljust(3)).encode("ascii")


def display_name(raw: bytes) -> str:
    """b"HELLO   TXT" -> "HELLO.TXT"."""
    base, kind = raw[:8].decode("ascii").rstrip(), raw[8:11].decode("ascii").rstrip()
    return f"{base}.{kind}" if kind else base


class FileSystem:
    """An 8080FS disk image, held in memory. Call image() for the bytes."""

    def __init__(self, image: bytes) -> None:
        if len(image) % SECTOR_SIZE or len(image) // SECTOR_SIZE <= DATA_START:
            raise FileSystemError("not a disk image (wrong size)")
        self.disk = bytearray(image)
        header = self.disk[:SECTOR_SIZE]
        if header[:6] != MAGIC or header[6] != VERSION:
            raise FileSystemError("the disk is not formatted")
        self.sectors = int.from_bytes(header[7:9], "little")

    @staticmethod
    def format(image: bytes) -> bytes:
        """Write a new header and an empty directory. The file data is not cleared."""
        sectors = len(image) // SECTOR_SIZE
        disk = bytearray(image)
        header = MAGIC + bytes([VERSION]) + sectors.to_bytes(2, "little")
        disk[:SECTOR_SIZE] = header.ljust(SECTOR_SIZE, b"\0")
        disk[SECTOR_SIZE:DATA_START * SECTOR_SIZE] = bytes(DIRECTORY_SECTORS * SECTOR_SIZE)
        return bytes(disk)

    @classmethod
    def blank(cls, sectors: int) -> "FileSystem":
        return cls(cls.format(bytes(sectors * SECTOR_SIZE)))

    def image(self) -> bytes:
        return bytes(self.disk)

    # --- The directory ---------------------------------------------------------------

    def _entry_offset(self, slot: int) -> int:
        return DIRECTORY_START * SECTOR_SIZE + slot * ENTRY_SIZE

    def _raw_entry(self, slot: int) -> bytes:
        offset = self._entry_offset(slot)
        return bytes(self.disk[offset:offset + ENTRY_SIZE])

    def entries(self) -> list[Entry]:
        """The files, in directory order."""
        found = []
        for slot in range(ENTRIES):
            raw = self._raw_entry(slot)
            if raw[11] & FLAG_IN_USE:
                found.append(Entry(slot, display_name(raw[:11]),
                                   int.from_bytes(raw[12:14], "little"),
                                   int.from_bytes(raw[14:16], "little")))
        return found

    def find(self, name: str) -> Entry | None:
        raw_name = directory_name(name)
        for entry in self.entries():
            if directory_name(entry.name) == raw_name:
                return entry
        return None

    # --- Files -----------------------------------------------------------------------

    def read(self, name: str) -> bytes:
        entry = self.find(name)
        if entry is None:
            raise FileSystemError(f"no such file: {name}")
        offset = entry.start * SECTOR_SIZE
        return bytes(self.disk[offset:offset + entry.length])

    def delete(self, name: str) -> None:
        entry = self.find(name)
        if entry is None:
            raise FileSystemError(f"no such file: {name}")
        offset = self._entry_offset(entry.slot)
        self.disk[offset:offset + ENTRY_SIZE] = bytes(ENTRY_SIZE)

    def write(self, name: str, data: bytes) -> Entry:
        """Save a file, replacing one with the same name."""
        raw_name = directory_name(name)
        if len(data) > MAX_FILE_SIZE:
            raise FileSystemError(f"a file can be at most {MAX_FILE_SIZE} bytes")
        if self.find(name):
            self.delete(name)
        start = self._first_fit(sectors_for(len(data)))
        slot = next((s for s in range(ENTRIES) if not self._raw_entry(s)[11] & FLAG_IN_USE), None)
        if slot is None:
            raise FileSystemError(f"the directory is full ({ENTRIES} files)")
        for i in range(sectors_for(len(data))):  # the last sector is padded with zeros
            chunk = data[i * SECTOR_SIZE:(i + 1) * SECTOR_SIZE].ljust(SECTOR_SIZE, b"\0")
            offset = (start + i) * SECTOR_SIZE
            self.disk[offset:offset + SECTOR_SIZE] = chunk
        entry = (raw_name + bytes([FLAG_IN_USE]) + start.to_bytes(2, "little")
                 + len(data).to_bytes(2, "little"))
        offset = self._entry_offset(slot)
        self.disk[offset:offset + ENTRY_SIZE] = entry
        return Entry(slot, display_name(raw_name), start, len(data))

    def _first_fit(self, needed: int) -> int:
        candidate = DATA_START
        moved = True
        while moved:
            moved = False
            for entry in self.entries():
                end = entry.start + entry.sectors
                if entry.sectors and candidate < end and entry.start < candidate + needed:
                    candidate = end  # overlaps this file: try just after it, and check again
                    moved = True
                    break
        if candidate + needed > self.sectors:
            raise FileSystemError("the disk is full")
        return candidate

    def free_sectors(self) -> int:
        return self.sectors - DATA_START - sum(entry.sectors for entry in self.entries())
