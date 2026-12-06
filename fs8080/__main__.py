"""Work with 8080FS disk images from the PC.

    python -m fs8080 disk.img new [sectors]     make a new, formatted disk (default 1024 = 256 KB)
    python -m fs8080 disk.img dir               list the files
    python -m fs8080 disk.img put FILE [NAME]   copy a PC file onto the disk
    python -m fs8080 disk.img get NAME [FILE]   copy a file off the disk
    python -m fs8080 disk.img del NAME          delete a file
    python -m fs8080 disk.img format            empty the disk (keeps its size)
    python -m fs8080 disk.img starter           copy the starter disk's files onto it (the
                                                newest README.TXT and programs); other
                                                files are left as they are
"""

import argparse
import sys
from pathlib import Path

from cpu8080.disk import DEFAULT_SECTORS, SECTOR_SIZE

from .filesystem import FileSystem, FileSystemError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m fs8080", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("disk", type=Path, help="the disk image")
    parser.add_argument("command", choices=["new", "dir", "put", "get", "del", "format", "starter"])
    parser.add_argument("arguments", nargs="*")
    args = parser.parse_args(argv)
    try:
        return run(args.disk, args.command, args.arguments)
    except (FileSystemError, OSError, ValueError) as error:
        print(f"{args.disk}: {error}", file=sys.stderr)
        return 1


def run(disk: Path, command: str, arguments: list[str]) -> int:
    if command == "new":
        sectors = int(arguments[0]) if arguments else DEFAULT_SECTORS
        disk.write_bytes(FileSystem.blank(sectors).image())
        print(f"{disk}: new disk, {sectors} sectors ({sectors * SECTOR_SIZE // 1024} KB)")
        return 0
    if command == "format":
        disk.write_bytes(FileSystem.format(disk.read_bytes()))
        print(f"{disk}: formatted")
        return 0

    fs = FileSystem(disk.read_bytes())
    if command == "dir":
        for entry in fs.entries():
            print(f"{entry.name:<13}{entry.length:>6}   sectors {entry.start}-"
                  f"{entry.start + max(entry.sectors, 1) - 1}")
        print(f"{len(fs.entries())} file(s), {fs.free_sectors()} sectors free")
        return 0
    if command == "put":
        source = Path(arguments[0])
        name = arguments[1] if len(arguments) > 1 else source.name
        entry = fs.write(name, source.read_bytes())
        print(f"{source} -> {entry.name}, {entry.length} bytes")
    elif command == "get":
        target = Path(arguments[1] if len(arguments) > 1 else arguments[0])
        target.write_bytes(fs.read(arguments[0]))
        print(f"{arguments[0].upper()} -> {target}")
        return 0
    elif command == "del":
        fs.delete(arguments[0])
        print(f"deleted {arguments[0].upper()}")
    elif command == "starter":
        from .starter import starter_files
        for name, data in starter_files().items():
            fs.write(name, data)
            print(f"{name}, {len(data)} bytes")
    disk.write_bytes(fs.image())
    return 0


if __name__ == "__main__":
    sys.exit(main())
