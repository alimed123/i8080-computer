"""Static checks on the microcode tables, without running anything.

Every program must have the shape of a real 8080 bus sequence, and must match the
datasheet values in opcodes.py (which were typed in independently).
"""

import pytest

from cpu8080.microcode import FETCH_STATES, PROGRAMS
from cpu8080.opcodes import OPCODES
from cpu8080.signals import (
    READ_CYCLES,
    WRITE_CYCLES,
    Addr,
    BusCycle,
    Cond,
    IfCond,
    Inc,
    Read,
    Write,
)

ALL_OPCODES = pytest.mark.parametrize("code", range(256), ids=lambda c: f"{c:02X}")


def ops_of(state, kind):
    return [op for op in state if isinstance(op, kind)]


def all_ops(program):
    return [op for cycle in program for state in cycle.states for op in state]


def test_every_opcode_has_microcode():
    assert len(PROGRAMS) == 256


@ALL_OPCODES
def test_states_match_datasheet(code):
    program = PROGRAMS[code]
    always = sum(len(c.states) for c in program if not c.only_if_cond)
    taken = sum(len(c.states) for c in program)
    assert (always, taken) == (OPCODES[code].states, OPCODES[code].states_taken)


@ALL_OPCODES
def test_pc_advances_by_instruction_size(code):
    """One PC+1 in the fetch, plus one per immediate byte read."""
    assert all_ops(PROGRAMS[code]).count(Inc("PC")) == OPCODES[code].size


@ALL_OPCODES
def test_m1_is_the_shared_fetch(code):
    m1 = PROGRAMS[code][0]
    assert m1.bus is BusCycle.FETCH
    assert m1.states[:3] == FETCH_STATES
    assert len(m1.states) in (4, 5)
    assert not m1.only_if_cond


@ALL_OPCODES
def test_bus_cycles_have_the_8080_shape(code):
    for number, cycle in enumerate(PROGRAMS[code][1:], start=2):
        where = f"M{number}"
        assert 3 <= len(cycle.states) <= 5, where
        assert cycle.bus is not BusCycle.FETCH, where
        if cycle.bus is BusCycle.BUS_IDLE:
            continue
        assert len(ops_of(cycle.states[0], Addr)) == 1, f"{where}: T1 must put an address out"
        if cycle.bus in (BusCycle.STACK_READ, BusCycle.STACK_WRITE):
            assert ops_of(cycle.states[0], Addr) == [Addr("SP")], where
        if cycle.bus in READ_CYCLES:
            assert len(ops_of(cycle.states[2], Read)) == 1, f"{where}: T3 must read the data bus"
        if cycle.bus in WRITE_CYCLES:
            assert len(ops_of(cycle.states[2], Write)) == 1, f"{where}: T3 must drive the data bus"


@ALL_OPCODES
def test_data_bus_is_used_only_in_t3_of_bus_cycles(code):
    for cycle in PROGRAMS[code]:
        for t, state in enumerate(cycle.states):
            if t != 2 or cycle.bus is BusCycle.BUS_IDLE:
                assert not ops_of(state, Read) and not ops_of(state, Write)


@ALL_OPCODES
def test_conditions_are_judged_before_use(code):
    program = PROGRAMS[code]
    conditional_cycles = [c.only_if_cond for c in program]
    # Once one cycle is conditional, all later ones are too (the instruction just ends early).
    assert conditional_cycles == sorted(conditional_cycles)
    uses_condition = any(conditional_cycles) or any(isinstance(op, IfCond) for op in all_ops(program))
    judged_in_m1_t4 = any(isinstance(op, Cond) for op in program[0].states[3])
    assert uses_condition == judged_in_m1_t4
