"""ALU tests.

Two independent sources of truth:
- worked examples from the Intel 8080/8085 Assembly Language Programming Manual;
- exhaustive checks against plain-integer definitions of each operation.
"""

import pytest

from cpu8080.alu import (
    FLAG_AC,
    FLAG_CY,
    FLAG_P,
    FLAG_S,
    FLAG_Z,
    FLAGS_ALL,
    FLAGS_FIXED_ONES,
    FLAGS_FIXED_ZEROS,
    AluOp,
    alu,
)
from cpu8080.opcodes import OPCODES

FLAG_BITS = {"S": FLAG_S, "Z": FLAG_Z, "AC": FLAG_AC, "P": FLAG_P, "CY": FLAG_CY}


def make_flags(s=False, z=False, ac=False, p=False, cy=False) -> int:
    flags = FLAGS_FIXED_ONES
    for on, bit in ((s, FLAG_S), (z, FLAG_Z), (ac, FLAG_AC), (p, FLAG_P), (cy, FLAG_CY)):
        if on:
            flags |= bit
    return flags


def result_flags(value: int, ac: bool, cy: bool) -> int:
    """Expected flags for an 8-bit result, from first principles."""
    even_parity = bin(value).count("1") % 2 == 0
    return make_flags(s=value >= 0x80, z=value == 0, ac=ac, p=even_parity, cy=cy)


def to_bcd(n: int) -> int:
    return (n // 10) << 4 | (n % 10)


# --- Examples from the Intel manual -------------------------------------------------
# (op, a, b, flags in, expected value, flags the manual states)

MANUAL_EXAMPLES = [
    (AluOp.ADD, 0x6C, 0x2E, make_flags(), 0x9A, {"S": 1, "Z": 0, "AC": 1, "P": 1, "CY": 0}),
    (AluOp.ADC, 0x42, 0x3D, make_flags(), 0x7F, {"S": 0, "Z": 0, "AC": 0, "P": 0, "CY": 0}),
    (AluOp.ADC, 0x42, 0x3D, make_flags(cy=True), 0x80, {"S": 1, "Z": 0, "AC": 1, "P": 0, "CY": 0}),
    (AluOp.SUB, 0x3E, 0x3E, make_flags(), 0x00, {"S": 0, "Z": 1, "AC": 1, "P": 1, "CY": 0}),
    (AluOp.SBB, 0x04, 0x02, make_flags(cy=True), 0x01, {"S": 0, "Z": 0, "AC": 1, "P": 0, "CY": 0}),
    (AluOp.DAA, 0x9B, 0x00, make_flags(), 0x01, {"AC": 1, "CY": 1}),
    (AluOp.RLC, 0xF2, 0x00, make_flags(), 0xE5, {"CY": 1}),
    (AluOp.RRC, 0xF2, 0x00, make_flags(), 0x79, {"CY": 0}),
    (AluOp.RAL, 0xB5, 0x00, make_flags(), 0x6A, {"CY": 1}),
    (AluOp.RAR, 0x6A, 0x00, make_flags(cy=True), 0xB5, {"CY": 0}),
    (AluOp.CMA, 0x51, 0x00, make_flags(), 0xAE, {}),
    (AluOp.INR, 0x00, 0x99, make_flags(), 0x9A, {}),
    (AluOp.DCR, 0x00, 0x40, make_flags(), 0x3F, {}),
]


@pytest.mark.parametrize(("op", "a", "b", "flags_in", "value", "stated"), MANUAL_EXAMPLES)
def test_manual_examples(op, a, b, flags_in, value, stated):
    result = alu(op, a, b, flags_in)
    assert result.value == value
    for name, expected in stated.items():
        assert bool(result.flags & FLAG_BITS[name]) == bool(expected), name


@pytest.mark.parametrize(
    ("a", "b", "cy", "z"),
    [
        (0x0A, 0x05, 0, 0),  # A > E
        (0x02, 0x05, 1, 0),  # A < E: borrow
        (0xE5, 0x05, 0, 0),  # unsigned compare: E5H > 05H even though E5H is negative
        (0x05, 0x05, 0, 1),  # equal
    ],
)
def test_manual_cmp_examples(a, b, cy, z):
    flags = alu(AluOp.CMP, a, b, make_flags()).flags
    assert bool(flags & FLAG_CY) == bool(cy)
    assert bool(flags & FLAG_Z) == bool(z)


# --- Exhaustive checks -------------------------------------------------------------


@pytest.mark.parametrize("op", [AluOp.ADD, AluOp.ADC])
def test_add_exhaustive(op):
    for carry_flag in (0, 1):
        flags_in = make_flags(cy=carry_flag)
        carry = carry_flag if op is AluOp.ADC else 0
        for a in range(256):
            for b in range(256):
                total = a + b + carry
                value = total % 256
                expected = result_flags(value, ac=(a % 16) + (b % 16) + carry >= 16, cy=total >= 256)
                assert alu(op, a, b, flags_in) == (value, expected), (a, b, carry_flag)


@pytest.mark.parametrize("op", [AluOp.SUB, AluOp.SBB, AluOp.CMP])
def test_sub_exhaustive(op):
    for borrow_flag in (0, 1):
        flags_in = make_flags(cy=borrow_flag)
        borrow = borrow_flag if op is AluOp.SBB else 0
        for a in range(256):
            for b in range(256):
                difference = a - b - borrow
                value = difference % 256
                # 8080: AC is set when the low nibble did NOT need to borrow.
                no_half_borrow = (a % 16) - (b % 16) - borrow >= 0
                expected = result_flags(value, ac=no_half_borrow, cy=difference < 0)
                assert alu(op, a, b, flags_in) == (value, expected), (a, b, borrow_flag)


@pytest.mark.parametrize(
    ("op", "function"),
    [
        (AluOp.ANA, lambda a, b: a & b),
        (AluOp.XRA, lambda a, b: a ^ b),
        (AluOp.ORA, lambda a, b: a | b),
    ],
)
def test_logic_exhaustive(op, function):
    flags_in = make_flags(s=True, z=True, ac=True, p=True, cy=True)
    for a in range(256):
        for b in range(256):
            value = function(a, b)
            # Only ANA sets AC (8080 quirk: OR of bit 3 of both inputs). CY is always cleared.
            ac = op is AluOp.ANA and bool((a | b) & 0x08)
            assert alu(op, a, b, flags_in) == (value, result_flags(value, ac=ac, cy=False)), (a, b)


def test_inr_dcr_exhaustive():
    for carry_flag in (0, 1):
        flags_in = make_flags(cy=carry_flag)
        for b in range(256):
            up = (b + 1) % 256
            assert alu(AluOp.INR, 0, b, flags_in) == (
                up,
                result_flags(up, ac=(b % 16) == 15, cy=carry_flag),
            ), b
            down = (b - 1) % 256
            assert alu(AluOp.DCR, 0, b, flags_in) == (
                down,
                result_flags(down, ac=(b % 16) >= 1, cy=carry_flag),
            ), b


@pytest.mark.parametrize("op", [AluOp.RLC, AluOp.RRC, AluOp.RAL, AluOp.RAR])
def test_rotates_exhaustive(op):
    # The rotate results are defined on bit strings here, independent of the shifts in alu.py.
    for other_flags in (0, FLAG_S | FLAG_Z | FLAG_AC | FLAG_P):
        for carry_flag in (0, 1):
            flags_in = FLAGS_FIXED_ONES | other_flags | carry_flag
            for a in range(256):
                bits = f"{a:08b}"
                match op:
                    case AluOp.RLC:
                        rotated, carry_out = bits[1:] + bits[0], bits[0]
                    case AluOp.RRC:
                        rotated, carry_out = bits[-1] + bits[:-1], bits[-1]
                    case AluOp.RAL:
                        rotated, carry_out = bits[1:] + str(carry_flag), bits[0]
                    case AluOp.RAR:
                        rotated, carry_out = str(carry_flag) + bits[:-1], bits[-1]
                expected = (int(rotated, 2), FLAGS_FIXED_ONES | other_flags | int(carry_out))
                assert alu(op, a, 0, flags_in) == expected, (a, carry_flag)


@pytest.mark.parametrize("carry_in", [0, 1])
def test_daa_gives_bcd_sums(carry_in):
    """ADD/ADC two BCD numbers, then DAA: the result must be the BCD sum."""
    op = AluOp.ADC if carry_in else AluOp.ADD
    for x in range(100):
        for y in range(100):
            added = alu(op, to_bcd(x), to_bcd(y), make_flags(cy=carry_in))
            adjusted = alu(AluOp.DAA, added.value, 0, added.flags)
            total = x + y + carry_in
            assert adjusted.value == to_bcd(total % 100), (x, y)
            assert bool(adjusted.flags & FLAG_CY) == (total >= 100), (x, y)


def test_daa_never_clears_carry():
    result = alu(AluOp.DAA, 0x00, 0, make_flags(cy=True))
    assert result.value == 0x60
    assert result.flags & FLAG_CY


def test_cma_stc_cmc():
    for flags_in in (make_flags(), make_flags(s=True, z=True, ac=True, p=True, cy=True)):
        for a in range(256):
            assert alu(AluOp.CMA, a, 0, flags_in) == (255 - a, flags_in)
        assert alu(AluOp.STC, 0x12, 0, flags_in).flags == flags_in | FLAG_CY
        assert alu(AluOp.CMC, 0x12, 0, flags_in).flags == flags_in ^ FLAG_CY


def test_fixed_flag_bits_hold_for_every_op():
    for op in AluOp:
        for flag_combo in range(32):
            flags_in = FLAGS_FIXED_ONES | sum(
                bit for i, bit in enumerate(FLAG_BITS.values()) if flag_combo >> i & 1
            )
            for a in range(0, 256, 15):
                for b in range(0, 256, 51):
                    result = alu(op, a, b, flags_in)
                    assert 0 <= result.value <= 0xFF
                    assert result.flags & FLAGS_FIXED_ONES, (op, a, b)
                    assert not result.flags & FLAGS_FIXED_ZEROS, (op, a, b)
                    assert result.flags & ~(FLAGS_ALL | FLAGS_FIXED_ONES) == 0


def test_unknown_op_is_rejected():
    with pytest.raises(ValueError):
        alu(len(AluOp), 0, 0, FLAGS_FIXED_ONES)


# --- AluOp numbering matches the opcode bits ----------------------------------------


def test_aluop_numbers_match_arithmetic_opcodes():
    for code in range(0x80, 0xC0):
        assert OPCODES[code].name == AluOp((code >> 3) & 7).name


def test_aluop_numbers_match_immediate_opcodes():
    immediate_names = {"ADI": "ADD", "ACI": "ADC", "SUI": "SUB", "SBI": "SBB",
                       "ANI": "ANA", "XRI": "XRA", "ORI": "ORA", "CPI": "CMP"}
    for code in range(0xC6, 0x100, 8):
        assert immediate_names[OPCODES[code].name] == AluOp((code >> 3) & 7).name


def test_aluop_numbers_match_accumulator_group():
    for code in range(0x07, 0x40, 8):
        assert OPCODES[code].name == AluOp(8 + ((code >> 3) & 7)).name
