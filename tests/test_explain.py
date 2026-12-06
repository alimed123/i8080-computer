import pytest

from cpu8080 import demo
from cpu8080.alu import FLAG_CY, FLAG_Z, FLAGS_FIXED_ONES
from cpu8080.bus import Bus
from cpu8080.cpu import CPU
from cpu8080.explain import changes, explain, format_flags, snapshot


@pytest.mark.parametrize("code", range(256), ids=lambda c: f"{c:02X}")
def test_every_opcode_has_an_explanation(code):
    program = [code, 0x34, 0x12]
    assert explain(lambda a: program[a], 0)


@pytest.mark.parametrize(
    ("program", "text"),
    [
        ([0x21, 0x10, 0x00], "HL = 0010H"),
        ([0x7E], "A = memory[HL]"),
        ([0x70], "memory[HL] = B"),
        ([0x3E, 0x05], "A = 05H"),
        ([0x80], "A = A + B"),
        ([0xDE, 0x01], "A = A - 01H - borrow"),
        ([0xBE], "compare A with memory[HL] (flags only)"),
        ([0xFE, 0x0D], "compare A with 0DH (flags only)"),
        ([0x34], "memory[HL] = memory[HL] + 1"),
        ([0x0B], "BC = BC - 1"),
        ([0x39], "HL = HL + SP"),
        ([0x1A], "A = memory[DE]"),
        ([0x32, 0x00, 0x20], "memory[2000H] = A"),
        ([0xF5], "push A and the flags onto the stack"),
        ([0xC3, 0x03, 0x00], "jump to 0003H"),
        ([0xCA, 0x0F, 0x00], "jump to 000FH if zero"),
        ([0xD4, 0x00, 0x30], "call 3000H if no carry"),
        ([0xF8], "return if minus"),
        ([0xEF], "call 0028H (restart 5)"),
        ([0xD3, 0x01], "send A to port 01H"),
        ([0xDB, 0x00], "A = input from port 00H"),
        ([0x76], "stop the CPU"),
    ],
)
def test_explanations(program, text):
    assert explain(lambda a: program[a], 0) == text


def run_one(program, **registers):
    bus = Bus()
    bus.load(0, bytes(program))
    cpu = CPU(bus)
    for name, value in registers.items():
        if name in ("BC", "DE", "HL", "SP"):
            cpu.datapath.regs.write16(name, value)
        else:
            cpu.datapath.write8(name, value)
    before = snapshot(cpu)
    ticks = cpu.step_instruction()
    return changes(before, snapshot(cpu), ticks)


@pytest.mark.parametrize(
    ("program", "registers", "text"),
    [
        ([0x31, 0x00, 0x00], {}, "SP=0000"),  # shown even though SP was already 0000H
        ([0x23], {"HL": 0x00FF}, "HL=0100"),
        ([0x0C], {}, "C=01  flags=....."),
        ([0x2F], {"A": 0x0F}, "A=F0"),  # CMA does not touch the flags
        # CMP: flags only. AC is set: on the 8080 it means "no borrow from the low nibble".
        ([0xB8], {"A": 0x05, "B": 0x05}, "flags=.ZAP."),
        ([0xEB], {"HL": 0x1111, "DE": 0x2222}, "DE=1111  HL=2222"),
        ([0xCD, 0x00, 0x30], {"SP": 0x2000}, "SP=1FFE  [1FFF]=00  [1FFE]=03  jumped to 3000"),
        ([0xD3, 0x01], {"A": 0x48}, "port 01 <- 48 'H'"),
        ([0x76], {}, "CPU halted"),
        ([0x00], {}, "nothing"),
    ],
)
def test_changes(program, registers, text):
    assert run_one(program, **registers) == text


def test_conditional_not_taken():
    # CZ with Z clear: the condition is false, so SP must not be reported as written.
    assert run_one([0xCC, 0x00, 0x30], SP=0x2000) == "condition false, not taken"


def test_format_flags():
    assert format_flags(FLAGS_FIXED_ONES) == "....."
    assert format_flags(FLAGS_FIXED_ONES | FLAG_Z | FLAG_CY) == ".Z..C"


def test_demo_brief_output(capsys):
    hello = "21 10 00 7E B7 CA 0F 00 D3 01 23 C3 03 00 00 76 48 45 4C 4C 4F 00".split()
    demo.main(["--brief", *hello])
    out = capsys.readouterr().out
    assert "0005  CA 0F 00  JZ 000FH" in out
    assert "port 01 <- 48 'H'" in out
    assert "Halted after 268 T-states." in out
    assert "Console output: 'HELLO'" in out
