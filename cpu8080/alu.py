"""Intel 8080 ALU.

The ALU is a pure function: given an operation, two 8-bit inputs and the current
flags, it returns an 8-bit result and the new flags. It keeps no state, so in VHDL
it becomes one combinational process (`case op is ...`).

The F register, and the decision whether to write the result back, belong to the
datapath. For example, CMP computes A - b exactly like SUB, but the datapath keeps
only the flags. DAD uses ADD then ADC on the two 8-bit halves and keeps only CY.

Inputs:
    a      accumulator side (the 8080's ACT latch); the operand of rotates, DAA, CMA
    b      temporary register side (the 8080's TMP); the operand of INR and DCR
    flags  current F register

a and b must already be in the range 0..255.
"""

from enum import IntEnum
from typing import NamedTuple

# F register layout, also the low byte of PSW (bit 7 to bit 0): S Z 0 AC 0 P 1 CY
FLAG_S = 0x80   # sign: copy of bit 7 of the result
FLAG_Z = 0x40   # zero: result is 0
FLAG_AC = 0x10  # auxiliary carry: carry out of bit 3 (used by DAA)
FLAG_P = 0x04   # parity: result has an even number of 1 bits
FLAG_CY = 0x01  # carry; after a subtraction it means borrow
FLAGS_ALL = FLAG_S | FLAG_Z | FLAG_AC | FLAG_P | FLAG_CY

FLAGS_FIXED_ONES = 0x02   # bit 1 always reads 1
FLAGS_FIXED_ZEROS = 0x28  # bits 5 and 3 always read 0


class AluOp(IntEnum):
    """ALU operations, numbered so the decoder can use opcode bits directly.

    0-7    bits 5-3 of the arithmetic/logic group (10ooosss and 11ooo110)
    8-15   bits 5-3 of the accumulator/carry group (00ooo111), plus 8
    16-17  increment / decrement of the b input (INR, DCR)
    """

    ADD = 0
    ADC = 1
    SUB = 2
    SBB = 3
    ANA = 4
    XRA = 5
    ORA = 6
    CMP = 7
    RLC = 8
    RRC = 9
    RAL = 10
    RAR = 11
    DAA = 12
    CMA = 13
    STC = 14
    CMC = 15
    INR = 16
    DCR = 17


class AluResult(NamedTuple):
    value: int
    flags: int


def _szp(value: int) -> int:
    """S, Z and P flag bits for an 8-bit result."""
    flags = value & FLAG_S
    if value == 0:
        flags |= FLAG_Z
    if value.bit_count() % 2 == 0:
        flags |= FLAG_P
    return flags


# S/Z/P for every byte value. In hardware this is a few gates; here a lookup is faster.
_SZP = tuple(_szp(v) for v in range(256))


def _add(a: int, b: int, carry_in: int) -> AluResult:
    total = a + b + carry_in
    value = total & 0xFF
    flags = _SZP[value] | FLAGS_FIXED_ONES
    if total > 0xFF:
        flags |= FLAG_CY
    if (a & 0x0F) + (b & 0x0F) + carry_in > 0x0F:
        flags |= FLAG_AC
    return AluResult(value, flags)


def _sub(a: int, b: int, borrow_in: int) -> AluResult:
    """a - b - borrow, done the way the 8080 does it: a + (~b) + (1 - borrow)."""
    result = _add(a, ~b & 0xFF, 1 - borrow_in)
    # The adder's carry out means "no borrow", so CY is inverted to mean "borrow".
    # AC is NOT inverted: on the 8080 it is the raw carry out of bit 3, which means
    # "no borrow out of the low nibble". (The Z80's H flag is the opposite.)
    return AluResult(result.value, result.flags ^ FLAG_CY)


def _daa(a: int, flags: int) -> AluResult:
    """Decimal adjust A after a BCD addition (ADD/ADC). Not valid after subtraction."""
    low = a & 0x0F
    high = a >> 4
    carry = flags & FLAG_CY
    correction = 0
    if flags & FLAG_AC or low > 9:
        correction |= 0x06
    # high >= 9 with low > 9: adding 6 to the low digit carries into the high digit,
    # turning a 9 into a 10, so the high digit needs correcting too.
    if carry or high > 9 or (high >= 9 and low > 9):
        correction |= 0x60
        carry = FLAG_CY
    result = _add(a, correction, 0)
    # CY is only ever set by DAA, never cleared.
    return AluResult(result.value, (result.flags & ~FLAG_CY) | carry)


# One function per operation, all with the same inputs: (a, b, flags) -> AluResult.
# In VHDL this is still one `case` statement; here a table of functions lets the
# compiled micro-operations (datapath.py) call the right one directly.

def _op_add(a: int, b: int, flags: int) -> AluResult:
    return _add(a, b, 0)


def _op_adc(a: int, b: int, flags: int) -> AluResult:
    return _add(a, b, flags & FLAG_CY)


def _op_sub(a: int, b: int, flags: int) -> AluResult:
    return _sub(a, b, 0)


def _op_sbb(a: int, b: int, flags: int) -> AluResult:
    return _sub(a, b, flags & FLAG_CY)


def _op_ana(a: int, b: int, flags: int) -> AluResult:
    value = a & b
    # 8080 quirk: AC is the OR of bit 3 of both inputs (the 8085 always sets it).
    ac = FLAG_AC if (a | b) & 0x08 else 0
    return AluResult(value, _SZP[value] | ac | FLAGS_FIXED_ONES)


def _op_xra(a: int, b: int, flags: int) -> AluResult:
    value = a ^ b
    return AluResult(value, _SZP[value] | FLAGS_FIXED_ONES)


def _op_ora(a: int, b: int, flags: int) -> AluResult:
    value = a | b
    return AluResult(value, _SZP[value] | FLAGS_FIXED_ONES)


def _op_rlc(a: int, b: int, flags: int) -> AluResult:
    bit7 = a >> 7
    return AluResult(((a << 1) | bit7) & 0xFF, (flags & ~FLAG_CY) | bit7)


def _op_rrc(a: int, b: int, flags: int) -> AluResult:
    bit0 = a & 0x01
    return AluResult((a >> 1) | (bit0 << 7), (flags & ~FLAG_CY) | bit0)


def _op_ral(a: int, b: int, flags: int) -> AluResult:
    return AluResult(((a << 1) | (flags & FLAG_CY)) & 0xFF, (flags & ~FLAG_CY) | (a >> 7))


def _op_rar(a: int, b: int, flags: int) -> AluResult:
    return AluResult((a >> 1) | ((flags & FLAG_CY) << 7), (flags & ~FLAG_CY) | (a & 0x01))


def _op_daa(a: int, b: int, flags: int) -> AluResult:
    return _daa(a, flags)


def _op_cma(a: int, b: int, flags: int) -> AluResult:
    return AluResult(~a & 0xFF, flags)


def _op_stc(a: int, b: int, flags: int) -> AluResult:
    return AluResult(a, flags | FLAG_CY)


def _op_cmc(a: int, b: int, flags: int) -> AluResult:
    return AluResult(a, flags ^ FLAG_CY)


def _op_inr(a: int, b: int, flags: int) -> AluResult:
    value = (b + 1) & 0xFF
    ac = FLAG_AC if (value & 0x0F) == 0 else 0
    return AluResult(value, (flags & FLAG_CY) | _SZP[value] | ac | FLAGS_FIXED_ONES)


def _op_dcr(a: int, b: int, flags: int) -> AluResult:
    value = (b - 1) & 0xFF
    # Same rule as SUB: AC means "no borrow out of the low nibble".
    ac = FLAG_AC if (value & 0x0F) != 0x0F else 0
    return AluResult(value, (flags & FLAG_CY) | _SZP[value] | ac | FLAGS_FIXED_ONES)


ALU_FUNCTIONS = (  # indexed by AluOp
    _op_add, _op_adc, _op_sub, _op_sbb, _op_ana, _op_xra, _op_ora, _op_sub,  # CMP = SUB
    _op_rlc, _op_rrc, _op_ral, _op_rar, _op_daa, _op_cma, _op_stc, _op_cmc,
    _op_inr, _op_dcr,
)


def alu(op: AluOp, a: int, b: int, flags: int) -> AluResult:
    """Run one ALU operation. Flags the operation does not affect pass through unchanged."""
    if not 0 <= op < len(ALU_FUNCTIONS):
        raise ValueError(f"unknown ALU operation: {op!r}")
    return ALU_FUNCTIONS[op](a, b, flags)
