"""The OS ROM (os8080/boot.asm): its layout, and each routine called on its own.

The shell's commands are tested in test_shell.py.
"""

import io
from pathlib import Path

import pytest

from asm8080 import assemble_file
from cpu8080 import computer as computer_module
from cpu8080.alu import FLAG_CY
from cpu8080.bus import ROM_SIZE
from cpu8080.computer import Computer, Keyboard, rom_from_program, rom_from_source
from cpu8080.disk import Disk
from cpu8080.interrupts import SOURCE_KEYBOARD

BOOT_ASM = Path(__file__).parent.parent / "os8080" / "boot.asm"
PROGRAM = assemble_file(BOOT_ASM)
ROM = rom_from_program(PROGRAM)
SYMBOLS = PROGRAM.symbols

RETURN_TO = 0xF000  # a HLT in RAM: called routines return here, and the CPU stops
STACK_TOP = 0xFF00
TEXT = 0x3000       # where test input text goes


def call(routine: str, text: str | None = None, keys: bytes = b"", disk: Disk | None = None,
         ram: dict[int, bytes] | None = None, max_cycles: int = 1_000_000,
         machine: Computer | None = None, **registers: int) -> Computer:
    """Call one ROM routine with the given registers; run until it returns.

    With `text`, the text (plus a 0 byte) is put in RAM at TEXT and DE points to it.
    With `keys`, they wait in the keyboard, and the keyboard interrupt is switched on
    (as BOOT does), so GETCHAR can get them. `disk` is put in the machine, and `ram`
    (address: bytes) in memory. With `machine`, the call is made on that machine
    (after a reset: its memory and disk stay as they are), instead of a new one.
    """
    if machine is None:
        machine = Computer(ROM, disk=disk)
    else:
        machine.reset()
    for address, data in (ram or {}).items():
        machine.bus.memory[address:address + len(data)] = data
    if keys:
        machine.bus.interrupts.mask = SOURCE_KEYBOARD
    regs = machine.cpu.datapath.regs
    if text is not None:
        data = text.encode("latin-1") + b"\0"
        machine.bus.memory[TEXT:TEXT + len(data)] = data
        regs.write16("DE", TEXT)
    for name, value in registers.items():
        if name in ("BC", "DE", "HL"):
            regs.write16(name, value)
        else:
            machine.cpu.datapath.write8(name, value)
    machine.console.keys.extend(keys)
    machine.bus.memory[RETURN_TO] = 0x76  # HLT
    machine.bus.memory[STACK_TOP - 2:STACK_TOP] = RETURN_TO.to_bytes(2, "little")
    regs.write16("SP", STACK_TOP - 2)
    regs.write16("PC", SYMBOLS[routine])
    machine.run(max_cycles=max_cycles)
    assert machine.cpu.halted and regs.read16("PC") == RETURN_TO + 1, f"{routine} did not return"
    assert regs.read16("SP") == STACK_TOP, f"{routine} left the stack unbalanced"
    return machine


def pairs(machine: Computer) -> tuple[int, int, int]:
    regs = machine.cpu.datapath.regs
    return regs.read16("BC"), regs.read16("DE"), regs.read16("HL")


def carry(machine: Computer) -> bool:
    return bool(machine.cpu.datapath.f & FLAG_CY)


# --- Layout ------------------------------------------------------------------------


def test_rom_layout():
    assert len(ROM) <= ROM_SIZE
    assert ROM[0] == 0xC3  # JMP BOOT at the reset address
    # The system call table: programs depend on these addresses, so they never change.
    table = {"SYS_PUTCHAR": ("PUTCHAR", 0x40), "SYS_PUTS": ("PUTS", 0x43),
             "SYS_PUTDEC": ("PUTDEC", 0x46), "SYS_NEWLINE": ("NEWLINE", 0x49),
             "SYS_GETCHAR": ("GETCHAR", 0x4C), "SYS_PUTHEX": ("PUTHEX", 0x4F),
             "SYS_KEYHIT": ("KEYHIT", 0x52), "SYS_UPTIME": ("UPTIME", 0x55),
             "SYS_MOUSE": ("MOUSE", 0x58), "SYS_CLICK": ("CLICK", 0x5B),
             "SYS_CLS": ("CLS", 0x5E), "SYS_GOTOXY": ("GOTOXY", 0x61),
             "SYS_FLOAD": ("FLOAD", 0x64), "SYS_FSAVE": ("FSAVE", 0x67),
             "SYS_FDEL": ("FDEL", 0x6A), "SYS_FDIR": ("FDIR", 0x6D),
             "SYS_ERRMSG": ("ERRMSG", 0x70)}
    assert {name for name in SYMBOLS if name.startswith("SYS_")} == set(table)
    for entry, (routine, address) in table.items():
        assert SYMBOLS[entry] == address, entry
        target = SYMBOLS[routine]
        assert ROM[address:address + 3] == bytes([0xC3, target & 0xFF, target >> 8]), entry


def test_boot_stops_at_the_prompt_waiting_for_a_key():
    machine = Computer(ROM)
    result = machine.run(max_cycles=1_000_000, until_idle=True)
    assert not result.halted
    assert machine.console.text == "8080 OS v0.7\r\nType HELP for a list of commands.\r\n> "
    # It waits in HLT, with interrupts on, for the keyboard interrupt to wake it.
    assert machine.cpu.halted and machine.cpu.datapath.inte


def test_rom_must_start_at_zero_and_fit():
    with pytest.raises(ValueError, match="must start at 0000H"):
        rom_from_source("  ORG 100H\n  HLT\n")
    with pytest.raises(ValueError, match="goes up to"):
        rom_from_source("  HLT\n  ORG 2000H\n  NOP\n")


# --- System calls --------------------------------------------------------------------


@pytest.mark.parametrize("value", [0, 1, 9, 10, 99, 100, 101, 255, 256, 999, 1000, 1001,
                                   5050, 9999, 10000, 10001, 12345, 32768, 60000, 65535])
def test_putdec(value):
    machine = call("PUTDEC", HL=value, BC=0x1122, DE=0x3344)
    assert machine.console.text == str(value)
    assert pairs(machine) == (0x1122, 0x3344, value)


@pytest.mark.parametrize("value", [0x00, 0x09, 0x0A, 0x0F, 0x10, 0x5A, 0x9F, 0xA0, 0xFF])
def test_puthex_keeps_a(value):
    machine = call("PUTHEX", A=value, BC=0x1122, DE=0x3344, HL=0x5566)
    assert machine.console.text == f"{value:02X}"
    assert machine.cpu.datapath.a == value
    assert pairs(machine) == (0x1122, 0x3344, 0x5566)


def test_puts_prints_up_to_the_zero_and_keeps_registers():
    machine = call("PUTS", HL=SYMBOLS["PROMPT"], BC=0x1122, DE=0x3344)
    assert machine.console.text == "> "
    assert pairs(machine) == (0x1122, 0x3344, SYMBOLS["PROMPT"])


def test_putchar_and_newline():
    assert call("PUTCHAR", A=ord("x")).console.text == "x"
    assert call("NEWLINE").console.text == "\r\n"


def test_getchar_waits_for_a_key():
    machine = call("GETCHAR", keys=b"q", BC=0x1122, DE=0x3344, HL=0x5566)
    assert machine.cpu.datapath.a == ord("q")
    assert pairs(machine) == (0x1122, 0x3344, 0x5566)


def test_system_call_table_entries_work():
    assert call("SYS_PUTDEC", HL=42).console.text == "42"
    assert call("SYS_PUTCHAR", A=ord("!")).console.text == "!"
    assert call("SYS_PUTHEX", A=0xBE).console.text == "BE"
    assert call("SYS_GETCHAR", keys=b"z").cpu.datapath.a == ord("z")


# --- Reading numbers and commands ----------------------------------------------------


@pytest.mark.parametrize(
    ("text", "value", "used"),
    [("0", 0x0, 1), ("FF", 0xFF, 2), ("  2100 rest", 0x2100, 6), ("FFFF", 0xFFFF, 4),
     ("0000FFFF", 0xFFFF, 8), ("ABCDEF", None, 0), ("10000", None, 0), ("G1", None, 0),
     ("", None, 0), ("  ", None, 0), ("12,3", 0x12, 2), ("9A", 0x9A, 2), ("@", None, 0)],
)
def test_gethex(text, value, used):
    machine = call("GETHEX", text=text)
    if value is None:
        assert carry(machine)
    else:
        assert not carry(machine)
        assert machine.cpu.datapath.regs.read16("HL") == value
        assert machine.cpu.datapath.regs.read16("DE") == TEXT + used


@pytest.mark.parametrize(
    ("text", "value", "used"),
    [("0", 0, 1), ("7", 7, 1), ("100", 100, 3), (" 361 x", 361, 4), ("65535", 65535, 5),
     ("65536", None, 0), ("99999", None, 0), ("x1", None, 0), ("", None, 0), ("12a", 12, 2)],
)
def test_getdec(text, value, used):
    machine = call("GETDEC", text=text)
    if value is None:
        assert carry(machine)
    else:
        assert not carry(machine)
        assert machine.cpu.datapath.regs.read16("HL") == value
        assert machine.cpu.datapath.regs.read16("DE") == TEXT + used


@pytest.mark.parametrize(
    ("text", "command"),
    [("HELP", "CMD_HELP"), ("MEM 10", "CMD_MEM"), ("SET", "CMD_SET"), ("GO 2100", "CMD_GO"),
     ("SUM 5", "CMD_SUM"), ("HELPX", None), ("ME", None), ("SUMMER", None), ("XYZ", None)],
)
def test_find(text, command):
    machine = call("FIND", text=text)
    regs = machine.cpu.datapath.regs
    if command is None:
        assert carry(machine)
        assert regs.read16("DE") == TEXT  # still at the start of the word
    else:
        assert not carry(machine)
        assert regs.read16("HL") == SYMBOLS[command]
        assert regs.read16("DE") == TEXT + len(text.split()[0])


@pytest.mark.parametrize("n", [1, 2, 10, 100, 255, 256, 361])
def test_sum_routine(n):
    assert call("SUM", HL=n).cpu.datapath.regs.read16("HL") == n * (n + 1) // 2


# --- The terminal runner ----------------------------------------------------------------


def test_keyboard_from_piped_input():
    keyboard = Keyboard(io.StringIO("ab\n\x04never read"))
    assert [keyboard.read() for _ in range(4)] == [ord("a"), ord("b"), 0x0D, None]
    assert Keyboard(io.StringIO("")).read() is None
    with pytest.raises(KeyboardInterrupt):
        Keyboard(io.StringIO("\x03")).read()


def test_computer_command_line(capsys):
    args = [str(BOOT_ASM), "--no-disk"]
    assert computer_module.main(args, stdin=io.StringIO("sum 10\n")) == 0
    out = capsys.readouterr().out
    assert "Sum of 1 to 10 = 55" in out
    assert "stopped (end of input)" in out


def test_computer_command_line_makes_a_disk(tmp_path, capsys):
    disk = tmp_path / "new.img"
    args = [str(BOOT_ASM), "--disk", str(disk)]
    assert computer_module.main(args, stdin=io.StringIO("dir\n")) == 0
    out = capsys.readouterr().out
    assert "made a new disk" in out
    assert "README.TXT" in out and "HI.COM" in out
