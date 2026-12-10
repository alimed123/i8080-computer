"""Box-drawing and block characters as rectangles of whole pixels.

A font draws "─" or "│" to fit its own idea of a character cell, and the cells of the
8080's screen are taller than a font's (they are 1.25 times the font size, so lines would
have gaps between rows) and not always a whole number of pixels. The font ROM of a real
text-mode display has no such problem: it draws these characters edge to edge. This does
the same: `shapes()` says which rectangles make up a character in a cell of w x h pixels,
so a line leaves one cell at exactly the pixel where the next cell's line begins.

The text window of the tkinter GUI, tools/render_screen.py and (in JavaScript, with the
same numbers) the browser demo all draw the graphics this way.
"""

# Single lines, as the arms that are drawn: (up, right, down, left).
LINES = {
    "─": (0, 1, 0, 1), "│": (1, 0, 1, 0), "┌": (0, 1, 1, 0), "┐": (0, 0, 1, 1),
    "└": (1, 1, 0, 0), "┘": (1, 0, 0, 1), "├": (1, 1, 1, 0), "┤": (1, 0, 1, 1),
    "┬": (0, 1, 1, 1), "┴": (1, 1, 0, 1), "┼": (1, 1, 1, 1),
}
# Double lines: "h" and "v" are straight; a corner is (+1 if its arms go right, +1 if down).
DOUBLE = {"═": "h", "║": "v", "╔": (1, 1), "╗": (-1, 1), "╚": (1, -1), "╝": (-1, -1)}
# Blocks: (top, bottom, how much of the cell's colour: 1 = solid).
BLOCKS = {"█": (0, 1, 1), "▀": (0, 0.5, 1), "▄": (0.5, 1, 1),
          "░": (0, 1, 0.25), "▒": (0, 1, 0.5), "▓": (0, 1, 0.75)}

Rect = tuple[int, int, int, int, float]   # x0, y0, x1, y1 (x1 and y1 not included), opacity


def is_graphic(char: str) -> bool:
    return char in LINES or char in DOUBLE or char in BLOCKS


def thickness(h: int) -> int:
    return max(1, round(h / 14))


def shapes(char: str, w: int, h: int) -> list[Rect] | None:
    """The rectangles that draw `char` in a w x h cell (None: not a graphic, use the font)."""
    t = thickness(h)
    low = t // 2          # a line t pixels thick centred on c covers c - low ... c - low + t
    high = t - low
    cx, cy = w // 2, h // 2

    def hline(y: int, x0: int, x1: int) -> Rect:
        return (min(x0, x1), y - low, max(x0, x1), y + high, 1)

    def vline(x: int, y0: int, y1: int) -> Rect:
        return (x - low, min(y0, y1), x + high, max(y0, y1), 1)

    if char in LINES:
        up, right, down, left = LINES[char]
        out: list[Rect] = []
        if left or right:
            out.append(hline(cy, 0 if left else cx - low, w if right else cx + high))
        if up or down:
            out.append(vline(cx, 0 if up else cy - low, h if down else cy + high))
        return out
    if char in DOUBLE:
        kind = DOUBLE[char]
        g = max(t + 1, round(w / 5))   # the two lines are 2g apart
        if kind == "h":
            return [hline(cy - g, 0, w), hline(cy + g, 0, w)]
        if kind == "v":
            return [vline(cx - g, 0, h), vline(cx + g, 0, h)]
        hd, vd = kind                  # which way the arms go: right/left, down/up
        edge_x, edge_y = (w if hd > 0 else 0), (h if vd > 0 else 0)
        out = []
        for side in (-1, 1):           # the outer line, then the inner one
            x, y = cx + side * hd * g, cy + side * vd * g
            out.append(hline(y, x - low if hd > 0 else x + high, edge_x))
            out.append(vline(x, y - low if vd > 0 else y + high, edge_y))
        return out
    if char in BLOCKS:
        top, bottom, opacity = BLOCKS[char]
        return [(0, round(h * top), w, round(h * bottom), opacity)]
    return None


def blend(foreground: tuple[int, int, int], background: tuple[int, int, int], opacity: float) -> tuple[int, int, int]:
    """`foreground` at `opacity` over `background`."""
    return tuple(round(f * opacity + b * (1 - opacity)) for f, b in zip(foreground, background))  # type: ignore[return-value]
