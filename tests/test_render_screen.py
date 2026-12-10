"""tools/render_screen.py draws frames and blocks without gaps between the rows."""

import importlib.util
import sys
from pathlib import Path

import pytest

pytest.importorskip("PIL")

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("render_screen", ROOT / "tools" / "render_screen.py")
render_screen = importlib.util.module_from_spec(spec)
sys.modules["render_screen"] = render_screen
spec.loader.exec_module(render_screen)

from cpu8080 import boxdraw  # noqa: E402
from cpu8080.computer import Computer  # noqa: E402
from cpu8080.screen import COLUMNS, SCREEN_START  # noqa: E402


def machine_showing(cells: dict[tuple[int, int], int]) -> Computer:
    """A computer whose video memory has these video codes at (row, column)."""
    machine = Computer(bytes(0x2000))
    for (row, column), code in cells.items():
        machine.bus.memory[SCREEN_START + row * COLUMNS + column] = code
    return machine


def cell_size(font) -> tuple[int, int]:
    ascent, descent = font.getmetrics()
    return round(font.getlength("M")), ascent + descent


def test_a_vertical_line_runs_through_the_rows_without_gaps():
    font = render_screen.load_font()
    w, h = cell_size(font)
    image = render_screen.render(machine_showing({(r, 3): 0x06 for r in range(5)}), font)  # │ x5
    x0, _, x1, _, _ = boxdraw.shapes("│", w, h)[0]
    left = render_screen.PADDING + 3 * w
    for y in range(render_screen.PADDING, render_screen.PADDING + 5 * h):
        for x in range(left + x0, left + x1):
            assert image.getpixel((x, y)) == render_screen.FOREGROUND, (x, y)
        assert image.getpixel((left + x1, y)) == render_screen.BACKGROUND, y  # and no wider


def test_a_horizontal_line_and_a_corner_join_up():
    font = render_screen.load_font()
    w, h = cell_size(font)
    cells = {(1, 0): 0x01, (1, 1): 0x05, (1, 2): 0x05, (1, 3): 0x02, (2, 0): 0x06, (2, 3): 0x06}
    image = render_screen.render(machine_showing(cells), font)   # ┌──┐ over │  │
    _, y0, _, y1, _ = boxdraw.shapes("─", w, h)[0]
    top = render_screen.PADDING + h
    for x in range(render_screen.PADDING + w // 2 + 1, render_screen.PADDING + 4 * w - w // 2 - 1):
        for y in range(top + y0, top + y1):
            assert image.getpixel((x, y)) == render_screen.FOREGROUND, (x, y)


def test_a_solid_block_fills_its_cells_and_shade_is_in_between():
    font = render_screen.load_font()
    w, h = cell_size(font)
    cells = {(r, c): 0x15 for r in (0, 1) for c in (0, 1)} | {(0, 3): 0x19}   # █ x4, ▒
    image = render_screen.render(machine_showing(cells), font)
    pad = render_screen.PADDING
    assert {image.getpixel((pad + x, pad + y)) for x in range(2 * w) for y in range(2 * h)} == {render_screen.FOREGROUND}
    shade = image.getpixel((pad + 3 * w + 1, pad + 1))
    assert render_screen.BACKGROUND < shade < render_screen.FOREGROUND
