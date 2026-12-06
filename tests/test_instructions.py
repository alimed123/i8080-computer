"""What each instruction group does: registers, flags, memory, stack and bus traffic.

The ALU itself is tested exhaustively in test_alu.py. Here we check that each
instruction gives it the right inputs and puts the result in the right place.
"""

import pytest

from cpu8080.alu import FLAG_AC, FLAG_CY, FLAG_P, FLAG_S, FLAG_Z, FLAGS_ALL, FLAGS_FIXED_ONES, AluOp, alu
from cpu8080.bus import Bus
from cpu8080.cpu import CPU, Tick
from cpu8080.opcodes import CONDITIONS, REGISTERS
from cpu8080.signals import BusCycle

MEM_READ, MEM_WRITE = BusCycle.MEM_READ, BusCycle.MEM_WRITE
STACK_READ, STACK_WRITE = BusCycle.STACK_READ, BusCycle.STACK_WRITE
IO_READ, IO_WRITE = BusCycle.IO_READ, BusCycle.IO_WRITE

REGS8 = [r for r in REGISTERS if r != "M"]  # B C D E H L A
PAIRS16 = ("BC", "DE", "HL", "SP", "PC", "WZ")
ALL_FLAGS_SET = FLAGS_FIXED_ONES | FLAGS_ALL
# Distinct values, so a wrong source register shows up.
DISTINCT = {"B": 0x11, "C": 0x22, "D": 0x33, "E": 0x44, "H": 0x55, "L": 0x66, "A": 0x6C}

# Condition -> (flag, value that makes it true). Written out here, separately from the CPU.
CONDITION_FLAGS = {"NZ": (FLAG_Z, False), "Z": (FLAG_Z, True), "NC": (FLAG_CY, False),
                   "C": (FLAG_CY, True), "PO": (FLAG_P, False), "PE": (FLAG_P, True),
                   "P": (FLAG_S, False), "M": (FLAG_S, True)}


def make_cpu(program: list[int], **registers: int) -> CPU:
    bus = Bus()
    bus.load(0x0000, bytes(program))
    cpu = CPU(bus)
    for name, value in registers.items():
        if name in PAIRS16:
            cpu.datapath.regs.write16(name, value)
        else:
            cpu.datapath.write8(name, value)
    return cpu


def run(cpu: CPU, instructions: int = 1) -> list[Tick]:
    ticks = []
    for _ in range(instructions):
        ticks += cpu.step_instruction()
    return ticks


def r8(cpu: CPU, name: str) -> int:
    return cpu.datapath.read8(name)


def r16(cpu: CPU, pair: str) -> int:
    return cpu.datapath.regs.read16(pair)


def transfers(ticks: list[Tick]) -> list[tuple[BusCycle, int, int]]:
    """Every byte on the data bus except opcode fetches: (cycle kind, address, value)."""
    return [(t.bus, t.address, t.data) for t in ticks if t.data is not None and t.bus is not BusCycle.FETCH]


def flags_making(cc: str, true: bool) -> int:
    flag, wanted = CONDITION_FLAGS[cc]
    return FLAGS_FIXED_ONES | (flag if wanted == true else 0)


# --- Arithmetic and logic --------------------------------------------------------------

ALU_OPS = pytest.mark.parametrize("op", list(AluOp)[:8], ids=lambda o: o.name)


@ALU_OPS
@pytest.mark.parametrize("src", REGS8)
def test_alu_with_register(op, src):
    flags_in = FLAGS_FIXED_ONES | FLAG_CY
    cpu = make_cpu([0x80 | op << 3 | REGISTERS.index(src)], **DISTINCT, F=flags_in)
    expected = alu(op, DISTINCT["A"], DISTINCT[src], flags_in)
    run(cpu)
    assert cpu.datapath.a == (DISTINCT["A"] if op is AluOp.CMP else expected.value)
    assert cpu.datapath.f == expected.flags
    assert all(r8(cpu, r) == DISTINCT[r] for r in REGS8 if r != "A")


@ALU_OPS
def test_alu_with_memory(op):
    flags_in = FLAGS_FIXED_ONES | FLAG_CY
    cpu = make_cpu([0x86 | op << 3], A=0x6C, HL=0x2345, F=flags_in)
    cpu.bus.memory[0x2345] = 0x2E
    expected = alu(op, 0x6C, 0x2E, flags_in)
    ticks = run(cpu)
    assert cpu.datapath.a == (0x6C if op is AluOp.CMP else expected.value)
    assert cpu.datapath.f == expected.flags
    assert transfers(ticks) == [(MEM_READ, 0x2345, 0x2E)]


@ALU_OPS
def test_alu_immediate(op):
    flags_in = FLAGS_FIXED_ONES | FLAG_CY
    cpu = make_cpu([0xC6 | op << 3, 0x2E], A=0x6C, F=flags_in)
    expected = alu(op, 0x6C, 0x2E, flags_in)
    run(cpu)
    assert cpu.datapath.a == (0x6C if op is AluOp.CMP else expected.value)
    assert cpu.datapath.f == expected.flags
    assert r16(cpu, "PC") == 2


@pytest.mark.parametrize(("op", "base"), [(AluOp.INR, 0x04), (AluOp.DCR, 0x05)], ids=["INR", "DCR"])
@pytest.mark.parametrize("reg", REGS8)
def test_inr_dcr_register(op, base, reg):
    flags_in = FLAGS_FIXED_ONES | FLAG_CY
    cpu = make_cpu([base | REGISTERS.index(reg) << 3], **{**DISTINCT, reg: 0x0F}, F=flags_in)
    expected = alu(op, 0, 0x0F, flags_in)
    run(cpu)
    assert r8(cpu, reg) == expected.value
    assert cpu.datapath.f == expected.flags
    assert cpu.datapath.f & FLAG_CY  # INR and DCR never touch CY


@pytest.mark.parametrize(("code", "after"), [(0x34, 0x00), (0x35, 0xFE)], ids=["INR M", "DCR M"])
def test_inr_dcr_memory(code, after):
    cpu = make_cpu([code], HL=0x2345)
    cpu.bus.memory[0x2345] = 0xFF
    ticks = run(cpu)
    assert cpu.bus.memory[0x2345] == after
    assert transfers(ticks) == [(MEM_READ, 0x2345, 0xFF), (MEM_WRITE, 0x2345, after)]


@pytest.mark.parametrize(("code", "pair"), [(0x03, "BC"), (0x13, "DE"), (0x23, "HL"), (0x33, "SP")])
def test_inx_wraps_and_keeps_flags(code, pair):
    cpu = make_cpu([code], **{pair: 0xFFFF}, F=ALL_FLAGS_SET)
    run(cpu)
    assert r16(cpu, pair) == 0x0000
    assert cpu.datapath.f == ALL_FLAGS_SET


@pytest.mark.parametrize(("code", "pair"), [(0x0B, "BC"), (0x1B, "DE"), (0x2B, "HL"), (0x3B, "SP")])
def test_dcx_wraps_and_keeps_flags(code, pair):
    cpu = make_cpu([code], **{pair: 0x0000}, F=FLAGS_FIXED_ONES)
    run(cpu)
    assert r16(cpu, pair) == 0xFFFF
    assert cpu.datapath.f == FLAGS_FIXED_ONES


@pytest.mark.parametrize(
    ("code", "registers", "hl", "carry"),
    [
        (0x09, {"HL": 0x1234, "BC": 0x4321}, 0x5555, False),
        (0x19, {"HL": 0xFFFF, "DE": 0x0001}, 0x0000, True),
        (0x29, {"HL": 0x8001}, 0x0002, True),  # DAD H doubles HL
        (0x39, {"HL": 0x1000, "SP": 0x2000}, 0x3000, False),
        (0x09, {"HL": 0x00FF, "BC": 0x0001}, 0x0100, False),  # carry from L into H
    ],
)
def test_dad(code, registers, hl, carry):
    # Start with CY set and the other flags set too: DAD must set or clear only CY.
    cpu = make_cpu([code], **registers, F=ALL_FLAGS_SET)
    ticks = run(cpu)
    assert r16(cpu, "HL") == hl
    assert cpu.datapath.f == (ALL_FLAGS_SET if carry else ALL_FLAGS_SET & ~FLAG_CY)
    assert transfers(ticks) == []  # M2 and M3 are internal (bus idle) cycles


@pytest.mark.parametrize("op", list(AluOp)[8:16], ids=lambda o: o.name)
@pytest.mark.parametrize("flags_in", [FLAGS_FIXED_ONES, ALL_FLAGS_SET], ids=["flags-clear", "flags-set"])
def test_accumulator_group(op, flags_in):
    cpu = make_cpu([0x07 | (op - 8) << 3], A=0xB5, F=flags_in)
    expected = alu(op, 0xB5, 0, flags_in)
    run(cpu)
    assert cpu.datapath.a == (0xB5 if op in (AluOp.STC, AluOp.CMC) else expected.value)
    assert cpu.datapath.f == expected.flags


def test_decimal_addition():
    cpu = make_cpu([0x3E, 0x38, 0xC6, 0x45, 0x27])  # MVI A,38H / ADI 45H / DAA
    run(cpu, 3)
    assert cpu.datapath.a == 0x83  # 38 + 45 = 83 in BCD


# --- Data transfer ---------------------------------------------------------------------


@pytest.mark.parametrize(("code", "pair"), [(0x02, "BC"), (0x12, "DE")])
def test_stax(code, pair):
    cpu = make_cpu([code], A=0x5A, **{pair: 0x3000})
    ticks = run(cpu)
    assert cpu.bus.memory[0x3000] == 0x5A
    assert transfers(ticks) == [(MEM_WRITE, 0x3000, 0x5A)]


@pytest.mark.parametrize(("code", "pair"), [(0x0A, "BC"), (0x1A, "DE")])
def test_ldax(code, pair):
    cpu = make_cpu([code], **{pair: 0x3000})
    cpu.bus.memory[0x3000] = 0x5A
    run(cpu)
    assert cpu.datapath.a == 0x5A


def test_sta_and_lda():
    cpu = make_cpu([0x32, 0x56, 0x34,   # STA 3456H
                    0x3E, 0x00,         # MVI A,00H
                    0x3A, 0x56, 0x34],  # LDA 3456H
                   A=0x5A)
    ticks = run(cpu)
    assert transfers(ticks) == [(MEM_READ, 0x0001, 0x56), (MEM_READ, 0x0002, 0x34),
                                (MEM_WRITE, 0x3456, 0x5A)]
    run(cpu, 2)
    assert cpu.datapath.a == 0x5A


def test_shld_and_lhld():
    cpu = make_cpu([0x22, 0x56, 0x34,   # SHLD 3456H
                    0x21, 0x00, 0x00,   # LXI H,0000H
                    0x2A, 0x56, 0x34],  # LHLD 3456H
                   HL=0xABCD)
    ticks = run(cpu)
    assert transfers(ticks)[2:] == [(MEM_WRITE, 0x3456, 0xCD), (MEM_WRITE, 0x3457, 0xAB)]
    run(cpu, 2)
    assert r16(cpu, "HL") == 0xABCD


def test_xchg():
    cpu = make_cpu([0xEB], HL=0x1111, DE=0x2222)
    run(cpu)
    assert (r16(cpu, "HL"), r16(cpu, "DE")) == (0x2222, 0x1111)


def test_sphl():
    cpu = make_cpu([0xF9], HL=0x3456)
    run(cpu)
    assert r16(cpu, "SP") == 0x3456


# --- Stack -----------------------------------------------------------------------------


@pytest.mark.parametrize(("code", "high", "low"),
                         [(0xC5, "B", "C"), (0xD5, "D", "E"), (0xE5, "H", "L"), (0xF5, "A", "F")])
def test_push(code, high, low):
    cpu = make_cpu([code], SP=0x3000, **{high: 0x12, low: 0xD7})
    ticks = run(cpu)
    assert r16(cpu, "SP") == 0x2FFE
    assert transfers(ticks) == [(STACK_WRITE, 0x2FFF, 0x12), (STACK_WRITE, 0x2FFE, 0xD7)]


@pytest.mark.parametrize(("code", "high", "low"), [(0xC1, "B", "C"), (0xD1, "D", "E"), (0xE1, "H", "L")])
def test_pop(code, high, low):
    cpu = make_cpu([code], SP=0x3000)
    cpu.bus.memory[0x3000:0x3002] = b"\x34\x12"
    ticks = run(cpu)
    assert (r8(cpu, high), r8(cpu, low), r16(cpu, "SP")) == (0x12, 0x34, 0x3002)
    assert transfers(ticks) == [(STACK_READ, 0x3000, 0x34), (STACK_READ, 0x3001, 0x12)]


def test_pop_psw_keeps_the_fixed_flag_bits():
    cpu = make_cpu([0xF1], SP=0x3000)
    cpu.bus.memory[0x3000:0x3002] = b"\xFF\x12"  # F = FFH, A = 12H
    run(cpu)
    assert cpu.datapath.a == 0x12
    assert cpu.datapath.f == 0xD7  # bits 5 and 3 forced to 0, bit 1 to 1


def test_xthl():
    cpu = make_cpu([0xE3], SP=0x3000, HL=0xABCD)
    cpu.bus.memory[0x3000:0x3002] = b"\x34\x12"
    ticks = run(cpu)
    assert (r16(cpu, "HL"), r16(cpu, "SP")) == (0x1234, 0x3000)
    assert transfers(ticks) == [(STACK_READ, 0x3000, 0x34), (STACK_READ, 0x3001, 0x12),
                                (STACK_WRITE, 0x3001, 0xAB), (STACK_WRITE, 0x3000, 0xCD)]


# --- Branch ----------------------------------------------------------------------------

CONDITION_CASES = pytest.mark.parametrize(
    ("i", "cc", "true"),
    [(i, cc, true) for i, cc in enumerate(CONDITIONS) for true in (True, False)],
    ids=lambda v: v if isinstance(v, str) else None,
)


@CONDITION_CASES
def test_conditional_jump(i, cc, true):
    cpu = make_cpu([0xC2 | i << 3, 0x34, 0x12], F=flags_making(cc, true))
    run(cpu)
    assert r16(cpu, "PC") == (0x1234 if true else 0x0003)


@CONDITION_CASES
def test_conditional_call(i, cc, true):
    cpu = make_cpu([0xC4 | i << 3, 0x34, 0x12], SP=0x3000, F=flags_making(cc, true))
    ticks = run(cpu)
    if true:
        assert (r16(cpu, "PC"), r16(cpu, "SP")) == (0x1234, 0x2FFE)
        assert transfers(ticks)[2:] == [(STACK_WRITE, 0x2FFF, 0x00), (STACK_WRITE, 0x2FFE, 0x03)]
    else:
        assert (r16(cpu, "PC"), r16(cpu, "SP")) == (0x0003, 0x3000)
        assert [t[0] for t in transfers(ticks)] == [MEM_READ, MEM_READ]  # operands only


@CONDITION_CASES
def test_conditional_return(i, cc, true):
    cpu = make_cpu([0xC0 | i << 3], SP=0x3000, F=flags_making(cc, true))
    cpu.bus.memory[0x3000:0x3002] = b"\x34\x12"
    ticks = run(cpu)
    if true:
        assert (r16(cpu, "PC"), r16(cpu, "SP")) == (0x1234, 0x3002)
    else:
        assert (r16(cpu, "PC"), r16(cpu, "SP")) == (0x0001, 0x3000)
        assert transfers(ticks) == []


@pytest.mark.parametrize("n", range(8))
def test_rst(n):
    cpu = make_cpu([0x00, 0xC7 | n << 3], SP=0x3000)  # NOP, then RST n at 0001H
    ticks = run(cpu, 2)
    assert (r16(cpu, "PC"), r16(cpu, "SP")) == (8 * n, 0x2FFE)
    assert transfers(ticks) == [(STACK_WRITE, 0x2FFF, 0x00), (STACK_WRITE, 0x2FFE, 0x02)]


def test_pchl():
    cpu = make_cpu([0xE9], HL=0x1234)
    run(cpu)
    assert r16(cpu, "PC") == 0x1234


# --- Input/output and machine control --------------------------------------------------


def test_out_prints_to_the_console():
    cpu = make_cpu([0xD3, 0x01], A=ord("H"))  # OUT 01H
    ticks = run(cpu)
    assert cpu.bus.console.text == "H"
    # The port number appears on both halves of the address bus.
    assert transfers(ticks) == [(MEM_READ, 0x0001, 0x01), (IO_WRITE, 0x0101, ord("H"))]
    assert [t.strobe for t in ticks if t.bus is IO_WRITE] == [None, None, "IOW"]


def test_in_reads_console_status_and_keys():
    cpu = make_cpu([0xDB, 0x00,   # IN 00H   status
                    0xDB, 0x01])  # IN 01H   key
    cpu.bus.console.keys.append(ord("k"))
    ticks = run(cpu)
    assert cpu.datapath.a == 0x01
    assert [t.strobe for t in ticks if t.bus is IO_READ] == [None, "IOR", "IOR"]
    run(cpu)
    assert cpu.datapath.a == ord("k")


def test_ei_and_di():
    cpu = make_cpu([0xFB, 0xF3])  # EI / DI
    run(cpu)
    assert cpu.datapath.inte
    run(cpu)
    assert not cpu.datapath.inte


# --- Whole programs (cycle counts worked out by hand from the datasheet) ---------------


def run_to_halt(cpu: CPU) -> None:
    for _ in range(10_000):
        if cpu.halted:
            return
        cpu.step_instruction()
    raise AssertionError("program did not halt")


def test_program_prints_a_string():
    cpu = make_cpu([
        0x21, 0x10, 0x00,  # 0000  LXI H,0010H
        0x7E,              # 0003  LOOP: MOV A,M
        0xB7,              # 0004  ORA A
        0xCA, 0x0F, 0x00,  # 0005  JZ DONE
        0xD3, 0x01,        # 0008  OUT 01H
        0x23,              # 000A  INX H
        0xC3, 0x03, 0x00,  # 000B  JMP LOOP
        0x00,              # 000E  NOP
        0x76,              # 000F  DONE: HLT
        *b"HELLO\x00",     # 0010  the string
    ])
    run_to_halt(cpu)
    assert cpu.bus.console.text == "HELLO"
    # LXI 10 + 5 x (MOV 7 + ORA 4 + JZ 10 + OUT 10 + INX 5 + JMP 10) + (MOV 7 + ORA 4 + JZ 10) + HLT 7
    assert cpu.cycles == 10 + 5 * 46 + 21 + 7


def test_program_multiplies_by_repeated_addition():
    cpu = make_cpu([
        0x3E, 0x00,        # 0000  MVI A,00H
        0x06, 0x07,        # 0002  MVI B,07H
        0x0E, 0x06,        # 0004  MVI C,06H
        0x80,              # 0006  LOOP: ADD B
        0x0D,              # 0007  DCR C
        0xC2, 0x06, 0x00,  # 0008  JNZ LOOP
        0x76,              # 000B  HLT
    ])
    run_to_halt(cpu)
    assert cpu.datapath.a == 42
    # 3 x MVI 7 + 6 x (ADD 4 + DCR 5 + JNZ 10) + HLT 7
    assert cpu.cycles == 21 + 6 * 19 + 7
