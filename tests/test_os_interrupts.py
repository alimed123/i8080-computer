"""The OS with interrupts: the clock, the keyboard buffer, and programs that use them."""

import re
from pathlib import Path

from cpu8080.computer import Computer, rom_from_file
from cpu8080.interrupts import CLOCK_HZ
from fs8080.starter import starter_image
from test_files import boot
from test_shell import type_line

ROM = rom_from_file(Path(__file__).parent.parent / "os8080" / "boot.asm")
SECOND = CLOCK_HZ  # T-states in one second


def booted() -> Computer:
    machine = Computer(ROM)
    machine.run(max_cycles=1_000_000, until_idle=True)
    return machine


def test_uptime_follows_the_cpu_time():
    machine = booted()
    machine.run(max_cycles=3 * SECOND)  # 3 seconds of waiting in HLT at the prompt
    assert re.fullmatch(r"Up for 3\.0\d seconds\n", type_line(machine, "uptime"))


def test_keys_typed_ahead_are_never_lost():
    machine = booted()
    machine.console.keys.extend(b"sum 1\r" * 20)  # 120 keys at once: far more than the buffer
    machine.run(max_cycles=20_000_000, until_idle=True)
    assert machine.console.text.count("Sum of 1 to 1 = 1") == 20
    assert not machine.console.keys


def test_a_program_sees_keys_typed_ahead():
    machine = booted()
    # CALL 0052H (KEYHIT) / STA 3000H / RET
    machine.bus.load(0x2100, bytes([0xCD, 0x52, 0x00, 0x32, 0x00, 0x30, 0xC9]))
    machine.console.keys.extend(b"go 2100\rAB")
    machine.run(max_cycles=1_000_000, until_idle=True)
    assert machine.bus.memory[0x3000] == 2  # A and B were waiting in the buffer


def test_interrupts_do_not_disturb_a_running_program():
    machine = booted()
    program = bytes([
        0x3E, 0x01, 0xD3, 0x0A,  # MVI A,1 / OUT 0AH: a timer tick every 1 ms, for this test
        0x01, 0x22, 0x11,        # LXI B,1122H
        0x11, 0x44, 0x33,        # LXI D,3344H
        0x21, 0x00, 0x30,        # LXI H,3000H
        0x3E, 0x77,              # MVI A,77H
        0x36, 0x00,              # MVI M,0         256 rounds of...
        0x35,                    # LOOP: DCR M
        *[0x00] * 20,            #   NOP x 20      ...100 T-states each
        0xC2, 0x11, 0x21,        #   JNZ LOOP
        0x32, 0x01, 0x30,        # STA 3001H       keep what A, HL, DE and BC hold now
        0x22, 0x02, 0x30,        # SHLD 3002H
        0xEB,                    # XCHG
        0x22, 0x04, 0x30,        # SHLD 3004H
        0x60, 0x69,              # MOV H,B / MOV L,C
        0x22, 0x06, 0x30,        # SHLD 3006H
        0x3E, 0x0A, 0xD3, 0x0A,  # MVI A,10 / OUT 0AH: back to the OS's 10 ms
        0xC9,                    # RET
    ])
    machine.bus.load(0x2100, program)
    hundredths_before = machine.bus.memory[0x2058]
    type_line(machine, "go 2100")
    saved = bytes(machine.bus.memory[0x3001:0x3008])
    assert saved == bytes([0x77, 0x00, 0x30, 0x44, 0x33, 0x22, 0x11])
    assert (machine.bus.memory[0x2058] - hundredths_before) % 100 >= 10  # many ticks came


def test_clock_program_counts_seconds_until_a_key():
    machine = boot(starter_image())
    machine.console.keys.extend(b"clock\r")
    machine.run(max_cycles=3 * SECOND + SECOND // 4)
    shown = machine.console.text.split("clock\r\n", 1)[1]
    for second in range(4):
        assert f"\r{second} seconds since power-on" in shown
    assert "\r4 seconds" not in shown
    machine.console.keys.append(ord("x"))
    machine.run(max_cycles=1_000_000, until_idle=True)
    assert machine.console.text.endswith("Press a key to stop.\r\n> ")
    assert machine.cpu.halted and machine.cpu.datapath.inte  # back at the prompt, waiting
