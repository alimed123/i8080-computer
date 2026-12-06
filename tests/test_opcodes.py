"""Opcode table tests.

The table in opcodes.py was typed in by hand from the datasheet. These tests re-derive
each instruction group from the 8080's encoding rules, so a typo in the table shows up
as a mismatch.
"""

from collections import Counter

import pytest

from cpu8080.opcodes import (
    CONDITIONS,
    OPCODES,
    REGISTER_PAIRS,
    REGISTERS,
    disassemble,
    hex_literal,
)

UNDOCUMENTED = {
    0x08: "NOP", 0x10: "NOP", 0x18: "NOP", 0x20: "NOP",
    0x28: "NOP", 0x30: "NOP", 0x38: "NOP",
    0xCB: "JMP a16", 0xD9: "RET",
    0xDD: "CALL a16", 0xED: "CALL a16", 0xFD: "CALL a16",
}


def test_table_covers_every_opcode_in_order():
    assert [op.code for op in OPCODES] == list(range(256))


def test_244_documented_opcodes():
    assert sum(op.documented for op in OPCODES) == 244


def test_undocumented_opcodes_are_aliases():
    documented = {op.mnemonic: op for op in OPCODES if op.documented}
    for code, mnemonic in UNDOCUMENTED.items():
        op = OPCODES[code]
        twin = documented[mnemonic]
        assert not op.documented
        assert op.mnemonic == mnemonic
        assert (op.size, op.states, op.states_taken) == (twin.size, twin.states, twin.states_taken)


def test_documented_mnemonics_are_unique():
    counts = Counter(op.mnemonic for op in OPCODES if op.documented)
    assert [m for m, n in counts.items() if n > 1] == []


def test_mov_group():
    for code in range(0x40, 0x80):
        op = OPCODES[code]
        if code == 0x76:  # MOV M,M is HLT
            assert (op.mnemonic, op.states) == ("HLT", 7)
            continue
        dst, src = REGISTERS[(code >> 3) & 7], REGISTERS[code & 7]
        assert op.mnemonic == f"MOV {dst},{src}"
        assert op.states == (7 if "M" in (dst, src) else 5)


def test_arithmetic_register_group():
    names = ("ADD", "ADC", "SUB", "SBB", "ANA", "XRA", "ORA", "CMP")
    for code in range(0x80, 0xC0):
        reg = REGISTERS[code & 7]
        op = OPCODES[code]
        assert op.mnemonic == f"{names[(code >> 3) & 7]} {reg}"
        assert op.states == (7 if reg == "M" else 4)


def test_arithmetic_immediate_group():
    names = ("ADI", "ACI", "SUI", "SBI", "ANI", "XRI", "ORI", "CPI")
    for i, name in enumerate(names):
        op = OPCODES[0xC6 | i << 3]
        assert (op.mnemonic, op.size, op.states) == (f"{name} d8", 2, 7)


def test_single_register_groups():
    for i, reg in enumerate(REGISTERS):
        memory = reg == "M"
        inr, dcr, mvi = OPCODES[0x04 | i << 3], OPCODES[0x05 | i << 3], OPCODES[0x06 | i << 3]
        assert (inr.mnemonic, inr.states) == (f"INR {reg}", 10 if memory else 5)
        assert (dcr.mnemonic, dcr.states) == (f"DCR {reg}", 10 if memory else 5)
        assert (mvi.mnemonic, mvi.size, mvi.states) == (f"MVI {reg},d8", 2, 10 if memory else 7)


def test_register_pair_groups():
    for i, pair in enumerate(REGISTER_PAIRS):
        stack_pair = "PSW" if pair == "SP" else pair
        expected = {
            0x01: (f"LXI {pair},d16", 3, 10),
            0x03: (f"INX {pair}", 1, 5),
            0x09: (f"DAD {pair}", 1, 10),
            0x0B: (f"DCX {pair}", 1, 5),
            0xC1: (f"POP {stack_pair}", 1, 10),
            0xC5: (f"PUSH {stack_pair}", 1, 11),
        }
        for base, (mnemonic, size, states) in expected.items():
            op = OPCODES[base | i << 4]
            assert (op.mnemonic, op.size, op.states) == (mnemonic, size, states)
    for i, pair in enumerate(REGISTER_PAIRS[:2]):  # STAX/LDAX only exist for B and D
        assert OPCODES[0x02 | i << 4].mnemonic == f"STAX {pair}"
        assert OPCODES[0x0A | i << 4].mnemonic == f"LDAX {pair}"


def test_conditional_groups():
    for i, cond in enumerate(CONDITIONS):
        ret, jump, call = OPCODES[0xC0 | i << 3], OPCODES[0xC2 | i << 3], OPCODES[0xC4 | i << 3]
        assert (ret.mnemonic, ret.size, ret.states, ret.states_taken) == (f"R{cond}", 1, 5, 11)
        assert (jump.mnemonic, jump.size, jump.states, jump.states_taken) == (f"J{cond} a16", 3, 10, 10)
        assert (call.mnemonic, call.size, call.states, call.states_taken) == (f"C{cond} a16", 3, 11, 17)


def test_rst_group():
    for n in range(8):
        op = OPCODES[0xC7 | n << 3]
        assert (op.mnemonic, op.size, op.states) == (f"RST {n}", 1, 11)


@pytest.mark.parametrize(
    ("code", "mnemonic", "size", "states"),
    [
        (0x00, "NOP", 1, 4),
        (0x22, "SHLD a16", 3, 16),
        (0x2A, "LHLD a16", 3, 16),
        (0x32, "STA a16", 3, 13),
        (0x3A, "LDA a16", 3, 13),
        (0x27, "DAA", 1, 4),
        (0xC3, "JMP a16", 3, 10),
        (0xC9, "RET", 1, 10),
        (0xCD, "CALL a16", 3, 17),
        (0xD3, "OUT p8", 2, 10),
        (0xDB, "IN p8", 2, 10),
        (0xE3, "XTHL", 1, 18),
        (0xE9, "PCHL", 1, 5),
        (0xEB, "XCHG", 1, 4),
        (0xF3, "DI", 1, 4),
        (0xF9, "SPHL", 1, 5),
        (0xFB, "EI", 1, 4),
    ],
)
def test_datasheet_spot_checks(code, mnemonic, size, states):
    op = OPCODES[code]
    assert (op.mnemonic, op.size, op.states, op.states_taken) == (mnemonic, size, states, states)


def test_size_matches_operand():
    sizes = {None: 1, "d8": 2, "p8": 2, "d16": 3, "a16": 3}
    for op in OPCODES:
        assert op.size == sizes[op.operand], op.mnemonic


# --- Disassembler ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "digits", "text"),
    [(0x00, 2, "00H"), (0x12, 2, "12H"), (0xFF, 2, "0FFH"), (0x1234, 4, "1234H"), (0xABCD, 4, "0ABCDH")],
)
def test_hex_literal(value, digits, text):
    assert hex_literal(value, digits) == text


@pytest.mark.parametrize(
    ("program", "text", "size"),
    [
        ([0x00], "NOP", 1),
        ([0x3E, 0xFF], "MVI A,0FFH", 2),
        ([0x21, 0x34, 0x12], "LXI H,1234H", 3),
        ([0xC3, 0x00, 0x00], "JMP 0000H", 3),
        ([0xCD, 0x00, 0xC0], "CALL 0C000H", 3),
        ([0xD3, 0x01], "OUT 01H", 2),
        ([0x7E], "MOV A,M", 1),
        ([0xCB, 0x00, 0x20], "JMP 2000H", 3),  # undocumented alias
    ],
)
def test_disassemble(program, text, size):
    assert disassemble(lambda addr: program[addr], 0) == (text, size)


def test_disassemble_wraps_at_end_of_memory():
    memory = bytearray(0x10000)
    memory[0xFFFF] = 0x3E  # MVI A,
    memory[0x0000] = 0x42  # 42H
    assert disassemble(memory.__getitem__, 0xFFFF) == ("MVI A,42H", 2)
