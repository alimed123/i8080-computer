"""Render the emulated 80x25 screen to PNG / GIF, headlessly (no tkinter, no display).

Boots the OS from ROM on a starter disk, types a short scripted session, and saves what
the emulated screen hardware shows after every step. This is how the pictures in
docs/images/ were made.

    pip install pillow
    python tools/render_screen.py                 writes docs/images/*.png and demo.gif
    python tools/render_screen.py --out some/dir

Characters 00H-1FH use the graphics set from cpu8080/screen.py. Bit 7 = inverse video.
The box-drawing and block characters are drawn as pixel-exact rectangles (cpu8080/boxdraw.py),
as in the GUI and the browser demo, so that frames join up with no gaps between rows.
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from cpu8080 import boxdraw  # noqa: E402
from cpu8080.computer import Computer, rom_from_file  # noqa: E402
from cpu8080.disk import Disk  # noqa: E402
from cpu8080.screen import COLUMNS, HIDDEN, INVERSE, ROWS, SCREEN_START, glyph  # noqa: E402
from fs8080.starter import starter_image  # noqa: E402

FOREGROUND = (0xD8, 0xF8, 0xD8)  # the same colours as gui8080/screen_window.py
BACKGROUND = (0x10, 0x14, 0x18)
CURSOR = (0x5F, 0x8F, 0x5F)
FONT_CANDIDATES = [
    "DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/dejavu/DejaVuSansMono.ttf",
    "C:/Windows/Fonts/consola.ttf",
    "/System/Library/Fonts/Menlo.ttc",
]
FONT_SIZE = 18
PADDING = 12


def load_font() -> ImageFont.FreeTypeFont:
    for name in FONT_CANDIDATES:
        try:
            return ImageFont.truetype(name, FONT_SIZE)
        except OSError:
            continue
    raise SystemExit("no monospaced TrueType font with box-drawing characters found "
                     "(install DejaVu Sans Mono)")


def render(machine: Computer, font: ImageFont.FreeTypeFont) -> Image.Image:
    """One picture of the screen: video memory as text, plus the text cursor."""
    cell_w = round(font.getlength("M"))
    ascent, descent = font.getmetrics()
    cell_h = ascent + descent
    image = Image.new("RGB", (COLUMNS * cell_w + 2 * PADDING, ROWS * cell_h + 2 * PADDING), BACKGROUND)
    draw = ImageDraw.Draw(image)
    memory = machine.bus.memory
    screen = machine.bus.screen
    for row in range(ROWS):
        for column in range(COLUMNS):
            byte = memory[SCREEN_START + row * COLUMNS + column]
            x, y = PADDING + column * cell_w, PADDING + row * cell_h
            at_cursor = (screen.cursor_column != HIDDEN
                         and (row, column) == (screen.cursor_row, screen.cursor_column))
            inverse = bool(byte & INVERSE)
            paper = FOREGROUND if inverse else CURSOR if at_cursor else BACKGROUND
            ink = BACKGROUND if inverse else FOREGROUND
            if paper != BACKGROUND:
                draw.rectangle([x, y, x + cell_w - 1, y + cell_h - 1], fill=paper)
            char = glyph(byte)
            if char == " ":
                continue
            shapes = boxdraw.shapes(char, cell_w, cell_h)
            if shapes is None:
                draw.text((x, y), char, font=font, fill=ink)
            for x0, y0, x1, y1, opacity in shapes or ():
                draw.rectangle([x + x0, y + y0, x + x1 - 1, y + y1 - 1], fill=boxdraw.blend(ink, paper, opacity))
    return image


def type_keys(machine: Computer, keys: str) -> None:
    machine.console.keys.extend(keys.encode("latin-1"))
    machine.run(max_cycles=50_000_000, until_idle=True)


def session(font: ImageFont.FreeTypeFont) -> dict[str, Image.Image]:
    """Boot, run a few commands, return named screenshots in the order they happened."""
    rom = rom_from_file(ROOT / "os8080" / "boot.asm")
    disk = Disk(sectors=len(starter_image()) // 256)
    disk.data[:] = starter_image()
    machine = Computer(rom, disk=disk)
    shots: dict[str, Image.Image] = {}
    machine.run(max_cycles=1_000_000, until_idle=True)
    shots["01-boot"] = render(machine, font)
    for name, command in [("02-dir", "DIR\r"), ("03-hi", "HI\r"), ("04-sum", "SUM 100\r"),
                          ("05-help", "HELP\r")]:
        type_keys(machine, command)
        shots[name] = render(machine, font)
    type_keys(machine, "CLS\r")
    type_keys(machine, "FILES\r")
    shots["06-files"] = render(machine, font)
    return shots


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "images")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    shots = session(load_font())
    for name, image in shots.items():
        image.save(args.out / f"{name}.png", optimize=True)
    frames = [im.convert("P", palette=Image.Palette.ADAPTIVE) for im in shots.values()]
    frames[0].save(args.out / "demo.gif", save_all=True, append_images=frames[1:],
                   duration=1500, loop=0, optimize=True)
    print(f"wrote {len(shots)} screenshots and demo.gif to {args.out}")


if __name__ == "__main__":
    main()
