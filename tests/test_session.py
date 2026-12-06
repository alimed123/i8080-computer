"""The GUI's logic (gui8080/session.py), tested without opening a window."""

from pathlib import Path

import pytest

from asm8080 import AssemblyError
from gui8080.session import SPEEDS, Session

ROOT = Path(__file__).parent.parent
BOOT = ROOT / "os8080" / "boot.asm"
HELLO = ROOT / "tests" / "programs" / "hello.asm"  # prints a message and halts


@pytest.fixture
def session() -> Session:
    s = Session()
    s.load(BOOT)
    return s


def test_load_gives_a_listing_with_addresses(session):
    assert session.path == BOOT
    first = session.line_of_address[0x0000]
    assert "JMP     BOOT" in session.listing[first][1]
    assert session.current_address() == 0x0000
    assert session.at_instruction_start
    assert session.next_state() == "M1 T1"


def test_step_tick_goes_inside_an_instruction(session):
    session.step_tick()                         # M1 T1 only puts PC on the address bus
    assert session.next_state() == "M1 T2"
    assert not session.at_instruction_start
    assert session.current_address() == 0x0000  # still the JMP
    assert session.changed == set()
    session.step_tick()                         # M1 T2: PC+1
    assert session.changed == {"PC"}
    assert len(session.history) == 2


def test_step_instruction_and_change_tracking(session):
    session.step_instruction()                  # JMP BOOT
    boot = session.program.symbols["BOOT"]
    assert session.current_address() == boot
    assert "PC" in session.changed
    session.step_instruction()                  # LXI SP,0000H: SP is already 0, so no change
    assert "SP" not in session.changed
    session.step_instruction()                  # XRA A: A stays 0, but the flags change
    assert session.changed == {"F", "IR", "PC"}
    session.step_instruction()                  # STA KEYHEAD: a memory write
    assert session.written == {session.program.symbols["KEYHEAD"]}
    while not session.written & {0xFFFF, 0xFFFE}:  # on to the first CALL, which pushes
        session.step_instruction()
    assert session.written == {0xFFFF, 0xFFFE}
    assert "SP" in session.changed
    assert session.instructions > 4


def test_run_to_halt():
    session = Session()
    session.load(HELLO)
    while not session.halted:
        session.run(10_000)
    assert session.console_text() == "HELLO, 8080!"
    hlt = session.current_address()
    assert session.computer.bus.memory[hlt] == 0x76  # the halted view points at the HLT
    assert session.next_state() == "halted"
    assert session.run(100) == 0                      # nothing more happens
    assert "HALTED" in session.status()


def test_the_os_waits_at_the_prompt(session):
    session.run(200_000)
    assert session.halted and not session.stopped  # waiting in HLT for the keyboard interrupt
    assert session.next_state() == "waiting (HLT)"
    assert "WAITING for an interrupt" in session.status()
    assert session.console_text() == "8080 OS v0.7\nType HELP for a list of commands.\n> "
    for char in "sum 4\r":
        session.send_key(char)
    session.run(200_000)
    assert session.console_text().endswith("> sum 4\nSum of 1 to 4 = 10\n> ")


def test_console_applies_backspaces_like_a_terminal(session):
    session.computer.console.output.extend(b"ab\x08c\r\nx\x08\x08\x08y")
    assert session.console_text() == "ac\ny"  # a backspace never goes back past a line end
    session.computer.console.output.extend(b"z")
    assert session.console_text() == "ac\nyz"


def test_run_stops_after_max_ticks(session):
    assert session.run(25) == 25
    assert session.computer.cpu.cycles == 25


def test_reset_keeps_memory_and_clears_the_console(session):
    session.run(150_000)  # past clearing the screen and printing the banner
    assert session.console_text()
    stack = session.computer.bus.memory[0xFFF0:0x10000]  # return addresses pushed so far
    assert any(stack)
    session.reset()
    assert session.console_text() == ""
    assert session.registers()["PC"] == 0
    assert session.instructions == 0 and not session.history
    assert session.computer.bus.memory[0xFFF0:0x10000] == stack


def test_history_is_limited(session):
    session.run(1_000)
    assert len(session.history) == 200


def test_bin_rom_has_no_listing_but_can_be_disassembled(tmp_path):
    rom = tmp_path / "rom.bin"
    rom.write_bytes(bytes([0x3E, 0x05, 0x76]))  # MVI A,05H / HLT
    s = Session()
    s.load(rom)
    assert s.listing == []
    assert [text for _, text in s.disassembly(0, 2)] == ["0000  3E 05       MVI A,05H",
                                                          "0002  76          HLT"]
    assert s.current_instruction() == (0, "MVI A,05H", "A = 05H")


def test_failed_load_keeps_the_old_machine(session, tmp_path):
    bad = tmp_path / "bad.asm"
    bad.write_text("  JMP NOWHERE\n")
    with pytest.raises(AssemblyError):
        session.load(bad)
    assert session.path == BOOT
    too_big = tmp_path / "big.bin"
    too_big.write_bytes(bytes(0x2001))
    with pytest.raises(ValueError):
        session.load(too_big)
    assert session.path == BOOT


def test_reload_picks_up_edits(tmp_path):
    source = tmp_path / "prog.asm"
    source.write_text("  MVI A,1\n  HLT\n")
    s = Session()
    s.load(source)
    source.write_text("  MVI A,2\n  HLT\n")
    s.reload()
    s.step_instruction()
    assert s.registers()["A"] == 2


def test_hex_dump(session):
    lines = session.hex_dump(0x0000, 2)
    assert lines[0].startswith("0000  C3 ")
    assert lines[1].startswith("0010  ")
    assert len(lines[0].split("  ")[1].split()) == 16


def test_keys_reach_the_console(session):
    session.send_key("a")
    session.send_key("\r")
    assert list(session.computer.console.keys) == [ord("a"), 13]


def test_an_interrupt_shows_the_rst_not_the_memory(session):
    from cpu8080.signals import BusCycle

    session.run(100_000)  # booted; waiting in HLT for an interrupt
    while not (session.history and session.history[-1].bus is BusCycle.INT_ACK):
        session.step_tick()  # until a timer tick is being taken
    assert session.interrupting
    assert session.current_instruction()[1] == "(interrupt)"
    session.step_tick()
    session.step_tick()  # T3: the controller has supplied RST 1
    _, text, meaning = session.current_instruction()
    assert (text, meaning) == ("RST 1", "call 0008H (restart 1)")
    session.step_instruction()
    assert not session.interrupting


def test_the_disk_stays_in_when_another_rom_is_loaded():
    from cpu8080.disk import Disk
    from fs8080.starter import starter_image

    disk = Disk(sectors=len(starter_image()) // 256)
    assert disk.data is not None
    disk.data[:] = starter_image()
    session = Session(disk)
    session.load(HELLO)
    session.load(BOOT)
    assert session.computer.bus.disk is disk
    assert session.status().endswith("disk: in memory")
    session.run(200_000)
    for char in "dir\r":
        session.send_key(char)
    session.run(500_000)
    assert "README.TXT" in session.console_text()


def test_speed_choices():
    assert SPEEDS["1 T-state/s"] == 1
    assert SPEEDS["as fast as possible"] is None
