"""The text screen and the mouse.

The screen shows video memory: 80 x 25 characters at E000H-E7CFH, one byte each, row by
row (row r starts at E000H + 80 * r). Bits 0-6 are the character; bit 7 shows it in
inverse video. The CPU just writes memory; the screen hardware reads it, as a VGA text
controller with a font ROM would on the FPGA.

The character set (the font ROM): 20H-7EH are ASCII. 00H-1FH and 7FH are graphics, for
drawing boxes and icons (see GRAPHICS below). The OS's PUTCHAR uses three of those codes
itself (BS 08H, LF 0AH, CR 0DH), so their pictures only show when a program writes them
into video memory.

    port 20H  OUT/IN  cursor column (0-79; FFH hides the cursor)
    port 21H  OUT/IN  cursor row (0-24)
    port 24H  IN      mouse column (0-79)
    port 25H  IN      mouse row (0-24)
    port 26H  IN      mouse buttons held now: bit 0 left, bit 1 right
    port 27H  OUT/IN  bit 0: show the mouse pointer
    port 28H  IN      mouse buttons pressed since this port was last read (reading clears it)

The mouse pointer is drawn by the screen hardware (it inverts the character under it), so
the CPU never redraws anything when the mouse moves. A button being pressed or released
asks for an interrupt (see interrupts.py); the request stays until the CPU takes it.
Presses are also latched (port 28H), so even a click that is over before the CPU gets
round to looking is not missed.
"""

SCREEN_START = 0xE000
COLUMNS = 80
ROWS = 25
SCREEN_END = SCREEN_START + COLUMNS * ROWS  # E7D0H, one past the end
INVERSE = 0x80

# The pictures of codes 00H-1FH: lines and corners (single and double), joints, blocks
# and shades, and a few shapes.
GRAPHICS = (" ┌┐└┘─│├"   # 00-07
            "◄┤♪┬┴☺┼═"   # 08-0F
            "║╔╗╚╝█▀▄"   # 10-17
            "░▒▓■●►▲▼")  # 18-1F
GRAPHIC_7F = "⌂"


def glyph(code: int) -> str:
    """What the screen shows for a byte of video memory (bit 7, inverse, aside)."""
    code &= 0x7F
    if code < 0x20:
        return GRAPHICS[code]
    return GRAPHIC_7F if code == 0x7F else chr(code)

CURSOR_COLUMN = 0x20
CURSOR_ROW = 0x21
MOUSE_COLUMN = 0x24
MOUSE_ROW = 0x25
MOUSE_BUTTONS = 0x26
MOUSE_POINTER = 0x27
MOUSE_PRESSES = 0x28
SCREEN_PORTS = (CURSOR_COLUMN, CURSOR_ROW, MOUSE_COLUMN, MOUSE_ROW, MOUSE_BUTTONS,
                MOUSE_POINTER, MOUSE_PRESSES)

BUTTON_LEFT = 0x01
BUTTON_RIGHT = 0x02
HIDDEN = 0xFF


class Mouse:
    def __init__(self) -> None:
        self.column = 0
        self.row = 0
        self.buttons = 0      # held now
        self.pressed = 0      # pressed since the buttons port was last read
        self.pointer = False  # does the screen show the pointer?
        self.pending = False  # a button changed: asking for an interrupt

    def move(self, column: int, row: int) -> None:
        """The mouse is now over this character cell (kept on the screen)."""
        self.column = min(max(column, 0), COLUMNS - 1)
        self.row = min(max(row, 0), ROWS - 1)

    def set_buttons(self, buttons: int) -> None:
        """The buttons held down now (bit 0 left, bit 1 right)."""
        if buttons != self.buttons:
            self.pressed |= buttons & ~self.buttons
            self.buttons = buttons
            self.pending = True

    def click(self, column: int, row: int, button: int = BUTTON_LEFT) -> None:
        """Move there, press the button and let go again."""
        self.move(column, row)
        self.set_buttons(self.buttons | button)
        self.set_buttons(self.buttons & ~button)

    def take_presses(self) -> int:
        """The buttons pressed since the last time anyone asked; asking clears them."""
        presses, self.pressed = self.pressed, 0
        return presses


class Screen:
    """The cursor registers and the mouse. The characters themselves are in memory."""

    def __init__(self) -> None:
        self.cursor_column = HIDDEN
        self.cursor_row = 0
        self.mouse = Mouse()

    def read(self, port: int) -> int:
        if port == CURSOR_COLUMN:
            return self.cursor_column
        if port == CURSOR_ROW:
            return self.cursor_row
        if port == MOUSE_COLUMN:
            return self.mouse.column
        if port == MOUSE_ROW:
            return self.mouse.row
        if port == MOUSE_BUTTONS:
            return self.mouse.buttons
        if port == MOUSE_PRESSES:
            return self.mouse.take_presses()
        return int(self.mouse.pointer)  # MOUSE_POINTER

    def write(self, port: int, value: int) -> None:
        if port == CURSOR_COLUMN:
            self.cursor_column = value
        elif port == CURSOR_ROW:
            self.cursor_row = value
        elif port == MOUSE_POINTER:
            self.mouse.pointer = bool(value & 1)
        # the mouse ports can only be read

    @staticmethod
    def rows(memory: bytes | bytearray) -> list[bytes]:
        """The 25 rows of video memory, 80 bytes each (bit 7 = inverse)."""
        return [bytes(memory[SCREEN_START + COLUMNS * r:SCREEN_START + COLUMNS * (r + 1)])
                for r in range(ROWS)]

    @staticmethod
    def text(memory: bytes | bytearray) -> list[str]:
        """The 25 rows as text, as the screen shows them (inverse video aside)."""
        return ["".join(glyph(b) for b in row) for row in Screen.rows(memory)]
