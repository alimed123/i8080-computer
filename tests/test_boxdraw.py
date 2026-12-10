"""Box-drawing characters drawn as rectangles join up from cell to cell, at any cell size."""

import pytest

from cpu8080 import boxdraw
from cpu8080.screen import GRAPHICS

SIZES = [(8, 10), (9, 17), (10, 20), (11, 22), (12, 23), (13, 26), (16, 32), (7, 13)]


def pixels(char: str, w: int, h: int) -> list[list[float]]:
    """The cell as a grid of opacities."""
    grid = [[0.0] * w for _ in range(h)]
    for x0, y0, x1, y1, opacity in boxdraw.shapes(char, w, h):
        assert 0 <= x0 < x1 <= w and 0 <= y0 < y1 <= h, (char, (x0, y0, x1, y1))
        for y in range(y0, y1):
            for x in range(x0, x1):
                grid[y][x] = opacity
    return grid


def edge(grid, side: str) -> tuple[float, ...]:
    return {"left": tuple(row[0] for row in grid), "right": tuple(row[-1] for row in grid),
            "top": tuple(grid[0]), "bottom": tuple(grid[-1])}[side]


@pytest.mark.parametrize("w,h", SIZES)
def test_lines_leave_one_cell_where_the_next_begins(w, h):
    for char in boxdraw.LINES:
        up, right, down, left = boxdraw.LINES[char]
        grid = pixels(char, w, h)
        horizontal, vertical = pixels("─", w, h), pixels("│", w, h)
        if right:   # the line's right end is the left end of any line with a left arm
            assert edge(grid, "right") == edge(horizontal, "right") == edge(pixels("┐", w, h), "left"), char
        if left:
            assert edge(grid, "left") == edge(horizontal, "left") == edge(pixels("┌", w, h), "right"), char
        if down:
            assert edge(grid, "bottom") == edge(vertical, "bottom") == edge(pixels("└", w, h), "top"), char
        if up:
            assert edge(grid, "top") == edge(vertical, "top") == edge(pixels("┌", w, h), "bottom"), char
        # and an arm that is not there leaves that edge empty
        if not right:
            assert not any(edge(grid, "right")), char
        if not up:
            assert not any(edge(grid, "top")), char


@pytest.mark.parametrize("w,h", SIZES)
def test_double_lines_join_each_other(w, h):
    horizontal, vertical = pixels("═", w, h), pixels("║", w, h)
    for char, arms in {"╔": ("right", "bottom"), "╗": ("left", "bottom"),
                       "╚": ("right", "top"), "╝": ("left", "top")}.items():
        grid = pixels(char, w, h)
        for arm in arms:
            straight = horizontal if arm in ("left", "right") else vertical
            assert edge(grid, arm) == edge(straight, arm), (char, arm)
            assert any(edge(grid, arm)), (char, arm)
    # the two lines of a corner are the same distance apart as in the straight ones
    assert sum(1 for v in edge(horizontal, "left") if v) == 2 * boxdraw.thickness(h)
    assert edge(horizontal, "left") == edge(horizontal, "right")


@pytest.mark.parametrize("w,h", SIZES)
def test_lines_are_centred_and_corners_close(w, h):
    grid = pixels("┼", w, h)
    t = boxdraw.thickness(h)
    assert sum(1 for v in edge(grid, "left") if v) == t       # one horizontal line, t thick
    assert sum(1 for v in edge(grid, "top") if v) == max(1, t)  # one vertical line
    for char in "┌┐└┘":
        assert any(any(row) for row in pixels(char, w, h))


@pytest.mark.parametrize("w,h", SIZES)
def test_blocks_fill_their_part_of_the_cell(w, h):
    assert all(v == 1 for row in pixels("█", w, h) for v in row)
    top, bottom = pixels("▀", w, h), pixels("▄", w, h)
    assert [bool(row[0]) for row in top].count(True) + [bool(row[0]) for row in bottom].count(True) == h
    assert edge(top, "top") == edge(bottom, "bottom") == (1.0,) * w
    assert {v for row in pixels("▒", w, h) for v in row} == {0.5}


def test_every_graphic_the_screen_has_is_drawn_or_left_to_the_font():
    drawn = [ch for ch in GRAPHICS if boxdraw.is_graphic(ch)]
    assert {"┌", "┐", "└", "┘", "─", "│", "├"} <= set(drawn)
    for ch in set(GRAPHICS):
        assert (boxdraw.shapes(ch, 10, 20) is None) == (not boxdraw.is_graphic(ch))


def test_blend():
    assert boxdraw.blend((200, 100, 0), (0, 0, 0), 0.5) == (100, 50, 0)
    assert boxdraw.blend((200, 100, 0), (0, 0, 40), 1) == (200, 100, 0)
