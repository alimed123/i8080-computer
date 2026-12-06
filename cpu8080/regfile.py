"""The 8080 register array: six 16-bit pairs, each made of two 8-bit registers.

    B   C      BC
    D   E      DE
    H   L      HL
    W   Z      WZ  (internal: holds addresses and data read from memory)
    SPH SPL    SP
    PCH PCL    PC

The accumulator A and the flags are not here. On the 8080 they sit next to the
ALU (see datapath.py). All pairs share one 16-bit incrementer/decrementer.

The values are kept in a dict, `cells`, which the datapath shares, so its compiled
micro-operations can reach every 8-bit register the same way.
"""

REGISTERS_8 = ("B", "C", "D", "E", "H", "L", "W", "Z", "SPH", "SPL", "PCH", "PCL")
_NAMES = frozenset(REGISTERS_8)

PAIRS = {  # pair name -> (high register, low register)
    "BC": ("B", "C"),
    "DE": ("D", "E"),
    "HL": ("H", "L"),
    "WZ": ("W", "Z"),
    "SP": ("SPH", "SPL"),
    "PC": ("PCH", "PCL"),
}


class RegisterFile:
    def __init__(self, cells: dict[str, int] | None = None) -> None:
        self.cells = {} if cells is None else cells
        self.reset()

    def reset(self) -> None:
        for name in REGISTERS_8:
            self.cells[name] = 0

    def read8(self, name: str) -> int:
        if name not in _NAMES:
            raise KeyError(name)
        return self.cells[name]

    def write8(self, name: str, value: int) -> None:
        if name not in _NAMES:
            raise KeyError(name)
        self.cells[name] = value & 0xFF

    def read16(self, pair: str) -> int:
        high, low = PAIRS[pair]
        return self.cells[high] << 8 | self.cells[low]

    def write16(self, pair: str, value: int) -> None:
        high, low = PAIRS[pair]
        self.cells[high] = (value >> 8) & 0xFF
        self.cells[low] = value & 0xFF

    def increment(self, pair: str) -> None:
        """The 16-bit incrementer. Wraps from FFFFH to 0000H."""
        self.write16(pair, self.read16(pair) + 1)

    def decrement(self, pair: str) -> None:
        """The 16-bit decrementer. Wraps from 0000H to FFFFH."""
        self.write16(pair, self.read16(pair) - 1)
