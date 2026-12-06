"""The disk the computer gets when it starts without one: formatted, with a few files.

The files come from os8080/files: README.TXT, and for every NAME.ASM there, the source
itself and NAME.COM, the program assembled from it (programs are loaded at 2100H).
"""

from pathlib import Path

from asm8080 import assemble
from cpu8080.disk import DEFAULT_SECTORS

from .filesystem import FileSystem

PROJECT = Path(__file__).resolve().parent.parent
FILES = PROJECT / "os8080" / "files"
DEFAULT_DISK = PROJECT / "disk.img"
PROGRAM_START = 0x2100


def starter_files() -> dict[str, bytes]:
    """The starter disk's files, by name, in the order they go onto it."""
    files = {"README.TXT": (FILES / "README.TXT").read_bytes()}
    for source_path in sorted(FILES.glob("*.ASM")):
        source = source_path.read_bytes()
        start, program = assemble(source.decode("latin-1"), source_path).image()
        if start != PROGRAM_START:
            raise ValueError(f"{source_path.name}: programs must start with ORG 2100H")
        files[source_path.name] = source
        files[source_path.with_suffix(".COM").name] = program
    return files


def starter_image(sectors: int = DEFAULT_SECTORS) -> bytes:
    fs = FileSystem.blank(sectors)
    for name, data in starter_files().items():
        fs.write(name, data)
    return fs.image()


def ensure_disk(path: Path) -> bool:
    """Make a starter disk at `path` if there is no file there. True if one was made."""
    if path.exists():
        return False
    path.write_bytes(starter_image())
    return True
