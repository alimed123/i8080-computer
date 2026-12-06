"""The keyboard's codes: what the 8080 reads from the console data port (01H) for a key.

A key that types a character sends its ASCII code (00H-7FH; Enter sends CR, 0DH, and
Backspace BS, 08H). The keys that move around and do not type anything send codes from
80H up, which no character uses. (On the FPGA, the keyboard controller turns the PS/2
keyboard's scan codes into these same codes.)

Here too are the tables that turn the PC's keys into these codes, for the GUI (Tk's key
names) and for the terminal (Windows console codes, and VT100/xterm escape sequences).
"""

KEY_UP = 0x80
KEY_DOWN = 0x81
KEY_LEFT = 0x82
KEY_RIGHT = 0x83
KEY_HOME = 0x84       # to the start of the line
KEY_END = 0x85        # to the end of the line
KEY_PAGE_UP = 0x86
KEY_PAGE_DOWN = 0x87
KEY_DELETE = 0x88     # delete the character at the cursor (Backspace: the one before it)

# The GUI: Tk's names for these keys (KP_: the numeric keypad, on some systems).
TK_KEYS = {"Up": KEY_UP, "Down": KEY_DOWN, "Left": KEY_LEFT, "Right": KEY_RIGHT,
           "Home": KEY_HOME, "End": KEY_END, "Prior": KEY_PAGE_UP, "Next": KEY_PAGE_DOWN,
           "Delete": KEY_DELETE,
           "KP_Up": KEY_UP, "KP_Down": KEY_DOWN, "KP_Left": KEY_LEFT, "KP_Right": KEY_RIGHT,
           "KP_Home": KEY_HOME, "KP_End": KEY_END, "KP_Prior": KEY_PAGE_UP,
           "KP_Next": KEY_PAGE_DOWN, "KP_Delete": KEY_DELETE}

# A Windows console sends these keys as two codes: 00H or E0H, then one of these.
WINDOWS_KEYS = {"H": KEY_UP, "P": KEY_DOWN, "K": KEY_LEFT, "M": KEY_RIGHT, "G": KEY_HOME,
                "O": KEY_END, "I": KEY_PAGE_UP, "Q": KEY_PAGE_DOWN, "S": KEY_DELETE}

# A VT100/xterm terminal sends them as ESC [ (or ESC O) and then one of these.
ANSI_KEYS = {"A": KEY_UP, "B": KEY_DOWN, "D": KEY_LEFT, "C": KEY_RIGHT, "H": KEY_HOME,
             "F": KEY_END, "1~": KEY_HOME, "7~": KEY_HOME, "4~": KEY_END, "8~": KEY_END,
             "5~": KEY_PAGE_UP, "6~": KEY_PAGE_DOWN, "3~": KEY_DELETE}


def key_code(char: str, keysym: str = "") -> int | None:
    """The code for a key pressed in the GUI: `char` is what it types (maybe nothing),
    `keysym` is Tk's name for it. None for keys the 8080's keyboard does not have
    (Shift, F1, characters outside ASCII, ...)."""
    if keysym in TK_KEYS:
        return TK_KEYS[keysym]
    if char == "\n":
        return 0x0D
    if len(char) == 1 and ord(char) < 0x80:
        return ord(char)
    return None
