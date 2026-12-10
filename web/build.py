"""Build the browser demo into a static site (default: _site/).

    python web/build.py [--out _site]

It writes:
    index.html, app.js, worker.js, style.css   the page (copied from web/)
    i8080.zip       the Python packages (cpu8080, asm8080, fs8080, web8080) and os8080/,
                    unpacked by Pyodide in the browser: the same code as on the PC
    boot.bin        the OS ROM, assembled here from os8080/boot.asm
    labels.json     the ROM's code labels (PUTS, GETCHAR...), for the debugger's listing
    programs.json   the labels of the programs on the disk (LIFE.COM...), found by their
                    first bytes when one is loaded at 2100H
    disk.img        a fresh starter disk (fs8080.starter), never anyone's own disk.img
    build.json      the HELP text from shell.asm, the commit, and the sizes
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fs8080.starter import starter_image  # noqa: E402
from web8080 import help_lines  # noqa: E402
from web8080.machine import programs_json, rom_and_labels  # noqa: E402

PACKAGES = ["cpu8080", "asm8080", "fs8080", "web8080"]
PAGE_FILES = ["index.html", "app.js", "worker.js", "style.css", "favicon.svg"]


def commit() -> str:
    sha = os.environ.get("GITHUB_SHA")
    if sha:
        return sha
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
                              text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def python_zip(path: Path) -> None:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for package in PACKAGES:
            for source in sorted((ROOT / package).glob("*.py")):
                archive.write(source, source.relative_to(ROOT).as_posix())
        for source in sorted((ROOT / "os8080").rglob("*")):
            if source.is_file() and source.suffix.lower() in (".asm", ".txt"):
                archive.write(source, source.relative_to(ROOT).as_posix())


def build(out: Path) -> dict:
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    for name in PAGE_FILES:
        shutil.copy2(ROOT / "web" / name, out / name)
    (out / ".nojekyll").write_text("")
    python_zip(out / "i8080.zip")
    rom, labels = rom_and_labels(ROOT / "os8080" / "boot.asm")
    (out / "boot.bin").write_bytes(rom)
    (out / "labels.json").write_text(json.dumps({f"{a:04X}": n for a, n in sorted(labels.items())}))
    (out / "programs.json").write_text(programs_json())
    (out / "disk.img").write_bytes(starter_image())
    info = {
        "commit": commit(),
        "built": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "help": help_lines(),
        "rom_bytes": len(rom),
        "files": {p.name: p.stat().st_size for p in sorted(out.iterdir()) if p.is_file()},
    }
    (out / "build.json").write_text(json.dumps(info, indent=1))
    return info


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=ROOT / "_site")
    args = parser.parse_args()
    info = build(args.out)
    for name, size in info["files"].items():
        print(f"{name:<14}{size:>9,} bytes")
    print(f"built {args.out} from {info['commit'][:7]}")


if __name__ == "__main__":
    main()
