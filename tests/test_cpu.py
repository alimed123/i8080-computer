"""Run instructions on the clock-level CPU and check results, timing and bus activity."""

from itertools import groupby

import pytest

from cpu8080 import demo
from cpu8080.alu import FLAG_AC, FLAG_CY, FLAG_P, FLAG_S, FLAG_Z, FLAGS_ALL, FLAGS_FIXED_ONES
from cpu8080.bus import Bus
from cpu8080.cpu import CPU, Tick
from cpu8080.opcodes import CONDITIONS, OPCODES, REGISTERS
from cpu8080.signals import BusCycle

FETCH, MEM_READ, MEM_WRITE = BusCycle.FETCH, BusCycle.MEM_READ, BusCycle.MEM_WRITE
STACK_READ, STACK_WRITE = BusCycle.STACK_READ, BusCycle.STACK_WRITE


def make_cpu(program: list[int]) -> CPU:
    bus = Bus()
    bus.load(0x0000, bytes(program))
    return CPU(bus)


def machine_cycles(ticks: list[Tick]) -> list[tuple[BusCycle, int]]:
    """(bus cycle kind, number of T-states) for each machine cycle."""
    return [(bus, len(list(group))) for (_, bus), group in groupby(ticks, lambda t: (t.m, t.bus))]


def transfers(ticks: list[Tick]) -> list[tuple[BusCycle, int, int]]:
    """Every byte that crossed the data bus: (cycle kind, address, value)."""
    return [(t.bus, t.address, t.data) for t in ticks if t.data is not None]


# --- Timing against the datasheet ----------------------------------------------------


def condition_is_true(code: int, flags: int) -> bool:
    """For conditional CALL/RET: does the condition in opcode bits 5-3 hold? (Written
    out separately from the datapath's table on purpose.)"""
    cc = CONDITIONS[(code >> 3) & 7]
    zero, carry = bool(flags & FLAG_Z), bool(flags & FLAG_CY)
    even, minus = bool(flags & FLAG_P), bool(flags & FLAG_S)
    return {"NZ": not zero, "Z": zero, "NC": not carry, "C": carry,
            "PO": not even, "PE": even, "P": not minus, "M": minus}[cc]


@pytest.mark.parametrize("flags", [FLAGS_FIXED_ONES, FLAGS_FIXED_ONES | FLAGS_ALL],
                         ids=["flags-clear", "flags-set"])
@pytest.mark.parametrize("code", range(256), ids=lambda c: f"{c:02X}")
def test_runtime_states_match_datasheet(code, flags):
    cpu = make_cpu([code, 0x34, 0x12])
    cpu.datapath.f = flags
    ticks = cpu.step_instruction()
    op = OPCODES[code]
    conditional = op.states != op.states_taken
    taken = conditional and condition_is_true(code, flags)
    assert len(ticks) == (op.states_taken if taken else op.states)
    assert ticks[-1].end_of_instruction
    assert not any(t.end_of_instruction for t in ticks[:-1])


# --- Bus behaviour -------------------------------------------------------------------


def test_fetch_strobes_and_address():
    ticks = make_cpu([0x00]).step_instruction()  # NOP
    assert [(t.m, t.t, t.strobe) for t in ticks] == [
        (1, 1, None), (1, 2, "MEMR"), (1, 3, "MEMR"), (1, 4, None)]
    assert all(t.address == 0x0000 for t in ticks)
    assert transfers(ticks) == [(FETCH, 0x0000, 0x00)]


def test_write_strobe_only_in_t3():
    cpu = make_cpu([0x36, 0x9A])  # MVI M,9AH
    cpu.datapath.regs.write16("HL", 0x3000)
    write_cycle = [t for t in cpu.step_instruction() if t.bus is MEM_WRITE]
    assert [t.strobe for t in write_cycle] == [None, None, "MEMW"]


# --- Instructions --------------------------------------------------------------------


def test_nop():
    cpu = make_cpu([0x00])
    cpu.step_instruction()
    assert cpu.datapath.regs.read16("PC") == 1


def test_mov_between_registers():
    names = [r for r in REGISTERS if r != "M"]
    for dst in names:
        for src in names:
            cpu = make_cpu([0x40 | REGISTERS.index(dst) << 3 | REGISTERS.index(src)])
            for value, name in enumerate(names, start=0x51):
                cpu.datapath.write8(name, value)
            expected = cpu.datapath.read8(src)
            cpu.step_instruction()
            assert cpu.datapath.read8(dst) == expected, f"MOV {dst},{src}"


def test_mov_from_memory():
    cpu = make_cpu([0x5E])  # MOV E,M
    cpu.datapath.regs.write16("HL", 0x2345)
    cpu.bus.memory[0x2345] = 0x77
    ticks = cpu.step_instruction()
    assert cpu.datapath.read8("E") == 0x77
    assert transfers(ticks) == [(FETCH, 0x0000, 0x5E), (MEM_READ, 0x2345, 0x77)]


def test_mov_to_memory():
    cpu = make_cpu([0x72])  # MOV M,D
    cpu.datapath.regs.write16("HL", 0x2345)
    cpu.datapath.write8("D", 0x66)
    ticks = cpu.step_instruction()
    assert cpu.bus.memory[0x2345] == 0x66
    assert transfers(ticks) == [(FETCH, 0x0000, 0x72), (MEM_WRITE, 0x2345, 0x66)]


def test_mvi_register():
    cpu = make_cpu([0x0E, 0x9A])  # MVI C,9AH
    cpu.step_instruction()
    assert cpu.datapath.read8("C") == 0x9A
    assert cpu.datapath.regs.read16("PC") == 2


def test_mvi_memory():
    cpu = make_cpu([0x36, 0x9A])  # MVI M,9AH
    cpu.datapath.regs.write16("HL", 0x3000)
    ticks = cpu.step_instruction()
    assert cpu.bus.memory[0x3000] == 0x9A
    assert transfers(ticks) == [(FETCH, 0x0000, 0x36), (MEM_READ, 0x0001, 0x9A),
                                (MEM_WRITE, 0x3000, 0x9A)]


@pytest.mark.parametrize(("code", "pair"), [(0x01, "BC"), (0x11, "DE"), (0x21, "HL"), (0x31, "SP")])
def test_lxi(code, pair):
    cpu = make_cpu([code, 0x34, 0x12])
    cpu.step_instruction()
    assert cpu.datapath.regs.read16(pair) == 0x1234
    assert cpu.datapath.regs.read16("PC") == 3


def test_add_m():
    cpu = make_cpu([0x86])  # ADD M, with the manual's example values
    cpu.datapath.regs.write16("HL", 0x2000)
    cpu.bus.memory[0x2000] = 0x2E
    cpu.datapath.a = 0x6C
    cpu.step_instruction()
    assert cpu.datapath.a == 0x9A
    f = cpu.datapath.f
    assert (bool(f & FLAG_S), bool(f & FLAG_Z), bool(f & FLAG_AC), bool(f & FLAG_P), bool(f & FLAG_CY)) == (
        True, False, True, True, False)


def test_jmp():
    cpu = make_cpu([0xC3, 0x34, 0x12])  # JMP 1234H
    cpu.step_instruction()
    assert cpu.datapath.regs.read16("PC") == 0x1234
    assert cpu.tick().address == 0x1234  # the next fetch


def test_call():
    cpu = make_cpu([0xCD, 0x34, 0x12])  # CALL 1234H
    cpu.datapath.regs.write16("SP", 0x3000)
    ticks = cpu.step_instruction()
    regs = cpu.datapath.regs
    assert (regs.read16("PC"), regs.read16("SP")) == (0x1234, 0x2FFE)
    assert machine_cycles(ticks) == [(FETCH, 5), (MEM_READ, 3), (MEM_READ, 3),
                                     (STACK_WRITE, 3), (STACK_WRITE, 3)]
    # Return address 0003H: high byte first, at SP-1, then the low byte at SP-2.
    assert transfers(ticks)[3:] == [(STACK_WRITE, 0x2FFF, 0x00), (STACK_WRITE, 0x2FFE, 0x03)]


def test_ret():
    cpu = make_cpu([0xC9])
    cpu.datapath.regs.write16("SP", 0x3000)
    cpu.bus.memory[0x3000:0x3002] = b"\x34\x12"
    ticks = cpu.step_instruction()
    regs = cpu.datapath.regs
    assert (regs.read16("PC"), regs.read16("SP")) == (0x1234, 0x3002)
    assert machine_cycles(ticks) == [(FETCH, 4), (STACK_READ, 3), (STACK_READ, 3)]


def test_hlt():
    cpu = make_cpu([0x76])
    ticks = cpu.step_instruction()
    assert len(ticks) == 7
    assert cpu.halted
    assert machine_cycles(ticks) == [(FETCH, 4), (BusCycle.HALT_ACK, 3)]
    for _ in range(3):  # stays halted, PC does not move
        assert cpu.step_instruction()[0].bus is BusCycle.HALTED
    assert cpu.datapath.regs.read16("PC") == 1


def test_reset():
    cpu = make_cpu([0x3E, 0x42, 0x76])  # MVI A,42H / HLT
    cpu.step_instruction()
    cpu.step_instruction()
    cpu.reset()
    assert (cpu.datapath.a, cpu.datapath.regs.read16("PC"), cpu.halted, cpu.cycles) == (0, 0, False, 0)


def test_demo_program():
    cpu = make_cpu(list(demo.PROGRAM))
    while not cpu.halted:
        cpu.step_instruction()
    dp = cpu.datapath
    assert (dp.a, dp.read8("B")) == (0x08, 0x08)
    assert (dp.regs.read16("SP"), dp.regs.read16("PC")) == (0x0000, 0x000F)
    assert cpu.bus.memory[0x2000] == 0x03
    assert cpu.cycles == 83
