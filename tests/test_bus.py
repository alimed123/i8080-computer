from cpu8080.bus import CONSOLE_DATA_PORT, CONSOLE_STATUS_PORT, ROM_SIZE, Bus
from cpu8080.signals import BusCycle


def test_rom_is_read_only_ram_is_writable():
    bus = Bus()
    bus.load(0x0000, b"\x11\x22")
    bus.write(BusCycle.MEM_WRITE, 0x0000, 0x99)
    bus.write(BusCycle.MEM_WRITE, ROM_SIZE - 1, 0x99)
    bus.write(BusCycle.STACK_WRITE, ROM_SIZE, 0x99)
    assert bus.read(BusCycle.MEM_READ, 0x0000) == 0x11
    assert bus.read(BusCycle.MEM_READ, ROM_SIZE - 1) == 0x00
    assert bus.read(BusCycle.MEM_READ, ROM_SIZE) == 0x99


def test_all_ram_bus():
    bus = Bus(rom_size=0)
    bus.write(BusCycle.MEM_WRITE, 0x0000, 0x99)
    assert bus.read(BusCycle.MEM_READ, 0x0000) == 0x99


def test_io_cycles_go_to_ports_not_memory():
    bus = Bus()
    # The 8080 puts the port number on both halves of the address bus.
    port_address = CONSOLE_DATA_PORT << 8 | CONSOLE_DATA_PORT
    bus.write(BusCycle.IO_WRITE, port_address, ord("H"))
    bus.write(BusCycle.IO_WRITE, port_address, ord("i"))
    assert bus.console.text == "Hi"
    assert bus.memory[port_address] == 0


def test_console_input():
    bus = Bus()
    assert bus.read(BusCycle.IO_READ, CONSOLE_STATUS_PORT) == 0x00
    bus.console.keys.extend(b"ab")
    assert bus.read(BusCycle.IO_READ, CONSOLE_STATUS_PORT) == 0x01
    assert bus.read(BusCycle.IO_READ, CONSOLE_DATA_PORT) == ord("a")
    assert bus.read(BusCycle.IO_READ, CONSOLE_DATA_PORT) == ord("b")
    assert bus.read(BusCycle.IO_READ, CONSOLE_STATUS_PORT) == 0x00


def test_unmapped_port_reads_ffh():
    assert Bus().read(BusCycle.IO_READ, 0x42) == 0xFF
