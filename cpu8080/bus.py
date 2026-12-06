"""The system bus: ROM, RAM and I/O ports.

    0000H - 1FFFH   ROM  (writes are ignored; the size can be changed, 0 = all RAM)
    2000H - FFFFH   RAM
    port 00H        console status: IN bit 0 = a key is waiting
    port 01H        console data:   OUT prints a character, IN reads a key
    ports 08H-0AH   the interrupt controller and the timer (see interrupts.py)
    ports 10H-15H   the disk, if there is one (see disk.py)
    ports 20H-27H   the screen's cursor and the mouse (see screen.py)
    E000H - E7CFH   video memory: plain RAM, which the screen shows

The bus cycle kind (from the CPU's status byte) decides between memory and I/O,
as the 8228 system controller does on a real board. For I/O cycles the 8080
puts the port number on both halves of the address bus; we use the low byte.
"""

from collections import deque
from collections.abc import Callable

from .disk import DISK_PORTS, Disk
from .interrupts import INTERRUPT_PORTS, InterruptController
from .screen import SCREEN_PORTS, Screen
from .signals import BusCycle

ROM_SIZE = 0x2000
CONSOLE_STATUS_PORT = 0x00
CONSOLE_DATA_PORT = 0x01
UNMAPPED_PORT_VALUE = 0xFF  # nothing drives the data bus; pull-ups read as FFH


class Console:
    def __init__(self) -> None:
        self.output = bytearray()
        self.keys: deque[int] = deque()
        self.waits = 0  # how often a program asked for a key when none was waiting

    def read(self, port: int) -> int:
        if port == CONSOLE_STATUS_PORT:
            if not self.keys:
                self.waits += 1
            return 0x01 if self.keys else 0x00
        if port == CONSOLE_DATA_PORT:
            return self.keys.popleft() if self.keys else 0x00
        return UNMAPPED_PORT_VALUE

    def write(self, port: int, value: int) -> None:
        if port == CONSOLE_DATA_PORT:
            self.output.append(value)

    @property
    def text(self) -> str:
        return self.output.decode("latin-1")


class Bus:
    def __init__(self, rom_size: int = ROM_SIZE, disk: Disk | None = None) -> None:
        self.memory = bytearray(0x10000)
        self.rom_size = rom_size
        self.console = Console()
        self.disk = disk
        self.screen = Screen()
        self.time: Callable[[], int] = lambda: 0  # the CPU's T-state counter; the CPU connects it
        self.interrupts = InterruptController(lambda: bool(self.console.keys), self.screen.mouse,
                                              lambda: self.time())

    def interrupt_requested(self) -> bool:
        """The CPU's INTR input."""
        return self.interrupts.requested()

    def acknowledge_interrupt(self) -> int:
        """The data bus during an INTA cycle: the instruction the interrupting device supplies."""
        return self.interrupts.acknowledge()

    def load(self, address: int, data: bytes) -> None:
        """Put bytes straight into memory, ROM included (like programming the ROM chip)."""
        self.memory[address:address + len(data)] = data

    def read(self, cycle: BusCycle, address: int) -> int:
        if cycle is BusCycle.IO_READ:
            return self.read_io(address & 0xFF)
        return self.read_memory(address)

    def write(self, cycle: BusCycle, address: int, value: int) -> None:
        if cycle is BusCycle.IO_WRITE:
            self.write_io(address & 0xFF, value)
        else:
            self.write_memory(address, value)

    # The CPU's compiled micro-operations know the cycle kind in advance and call these.

    def read_memory(self, address: int) -> int:
        return self.memory[address]

    def write_memory(self, address: int, value: int) -> None:
        if address >= self.rom_size:
            self.memory[address] = value

    def read_io(self, port: int) -> int:
        if port in DISK_PORTS:
            return self.disk.read(port) if self.disk else UNMAPPED_PORT_VALUE
        if port in INTERRUPT_PORTS:
            return self.interrupts.read(port)
        if port in SCREEN_PORTS:
            return self.screen.read(port)
        return self.console.read(port)

    def write_io(self, port: int, value: int) -> None:
        if port in DISK_PORTS:
            if self.disk:
                self.disk.write(port, value)
        elif port in INTERRUPT_PORTS:
            self.interrupts.write(port, value)
        elif port in SCREEN_PORTS:
            self.screen.write(port, value)
        else:
            self.console.write(port, value)
