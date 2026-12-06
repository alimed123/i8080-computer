"""Open the 8080 computer window.

    python -m gui8080                      boots os8080/boot.asm, with the disk disk.img
    python -m gui8080 examples/hello.asm   any ROM: an .asm source or a .bin image
    python -m gui8080 --disk other.img     another disk image (made if it is not there)
    python -m gui8080 --no-disk            no disk at all
"""

import argparse
import sys
import tkinter as tk
from pathlib import Path

from cpu8080.disk import Disk
from fs8080.starter import DEFAULT_DISK, ensure_disk

from .app import DEFAULT_ROM, App


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m gui8080", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("rom", type=Path, nargs="?", default=DEFAULT_ROM,
                        help="ROM to load (default: os8080/boot.asm)")
    parser.add_argument("--disk", type=Path, default=DEFAULT_DISK,
                        help="disk image (default: disk.img in the project; made if it is not there)")
    parser.add_argument("--no-disk", action="store_true", help="run without a disk")
    args = parser.parse_args(argv)
    disk = None
    if not args.no_disk:
        ensure_disk(args.disk)
        disk = Disk.open(args.disk)
    if sys.platform == "win32":  # sharp text on high-resolution screens
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    root = tk.Tk()
    App(root, args.rom, disk)
    root.mainloop()


if __name__ == "__main__":
    main()
