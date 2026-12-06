"""The programs in examples/ assemble and behave as their comments say.

Checking the 1-second delay means running 2 million T-states (a few seconds), so that
test only runs when asked:  $env:CPU8080_SLOW_TESTS = "1"; python -m pytest tests/test_examples.py
"""

import os
from pathlib import Path

import pytest

from asm8080 import assemble
from cpu8080.computer import Computer, rom_from_program

EXAMPLES = Path(__file__).parent.parent / "examples"
slow = pytest.mark.skipif(os.environ.get("CPU8080_SLOW_TESTS") != "1",
                          reason="takes seconds; set CPU8080_SLOW_TESTS=1 to run")


@pytest.mark.parametrize("path", sorted(EXAMPLES.glob("*.asm")), ids=lambda p: p.name)
def test_example_assembles_as_a_rom(path):
    rom_from_program(assemble(path.read_text()))


def test_hello_prints_its_first_character_straight_away():
    machine = Computer(rom_from_program(assemble((EXAMPLES / "hello.asm").read_text())))
    machine.run(max_cycles=1_000)
    assert machine.console.text == "H"  # ...and now it is waiting in DELAY_1S


@slow
def test_hello_delay_is_one_second_at_2_mhz():
    program = assemble((EXAMPLES / "hello.asm").read_text())
    machine = Computer(rom_from_program(program))
    regs = machine.cpu.datapath.regs
    machine.bus.memory[0xF000] = 0x76  # DELAY_1S returns to a HLT (7 T-states)
    machine.bus.memory[0xFEFE:0xFF00] = (0xF000).to_bytes(2, "little")
    regs.write16("SP", 0xFEFE)
    regs.write16("PC", program.symbols["DELAY_1S"])
    cycles = machine.run().cycles - 7 + 17  # without our HLT, with the CALL that gets there
    assert cycles == 2_000_204  # as worked out in the comment in hello.asm: 1.0001 s
