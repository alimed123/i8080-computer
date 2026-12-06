import pytest

from cpu8080.regfile import PAIRS, REGISTERS_8, RegisterFile


def test_starts_at_zero():
    regs = RegisterFile()
    assert all(regs.read8(name) == 0 for name in REGISTERS_8)


def test_pairs_are_high_byte_first():
    regs = RegisterFile()
    for pair, (high, low) in PAIRS.items():
        regs.write16(pair, 0x1234)
        assert (regs.read8(high), regs.read8(low)) == (0x12, 0x34), pair
        regs.write8(high, 0xAB)
        regs.write8(low, 0xCD)
        assert regs.read16(pair) == 0xABCD, pair


def test_values_are_masked():
    regs = RegisterFile()
    regs.write8("B", 0x1FF)
    assert regs.read8("B") == 0xFF
    regs.write16("HL", 0x12345)
    assert regs.read16("HL") == 0x2345


@pytest.mark.parametrize("pair", PAIRS)
def test_increment_and_decrement_wrap(pair):
    regs = RegisterFile()
    regs.write16(pair, 0xFFFF)
    regs.increment(pair)
    assert regs.read16(pair) == 0x0000
    regs.decrement(pair)
    assert regs.read16(pair) == 0xFFFF
    regs.write16(pair, 0x00FF)
    regs.increment(pair)  # carry from the low byte into the high byte
    assert regs.read16(pair) == 0x0100


def test_reset_clears_everything():
    regs = RegisterFile()
    for pair in PAIRS:
        regs.write16(pair, 0xBEEF)
    regs.reset()
    assert all(regs.read8(name) == 0 for name in REGISTERS_8)


def test_unknown_register_names_are_rejected():
    regs = RegisterFile()
    with pytest.raises(KeyError):
        regs.write8("Q", 1)
    with pytest.raises(KeyError):
        regs.read16("XY")
