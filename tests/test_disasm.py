"""The listing disassembler (cpu8080/disasm.py): runs of instructions, labels, targets,
and finding the instructions before an address."""

from pathlib import Path

import pytest

from asm8080 import assemble
from cpu8080 import disasm
from cpu8080.opcodes import OPCODES

SOURCE = """
        ORG     0100H
START:  LXI     SP,0000H
        MVI     A,42H
LOOP:   CALL    PRINT
        DCR     A
        JNZ     LOOP
        RST     1
        HLT
PRINT:  OUT     01H
        CZ      PRINT
        RET
TEXT:   DB      'HI',0
"""


@pytest.fixture(scope="module")
def program():
    return assemble(SOURCE)


def reader(program):
    memory = program.memory
    return lambda address: memory.get(address, 0)


def test_lines_decode_one_after_another(program):
    out = disasm.lines(reader(program), 0x0100, 7)
    assert [(line.address, line.text) for line in out] == [
        (0x0100, "LXI SP,0000H"),
        (0x0103, "MVI A,42H"),
        (0x0105, "CALL 010EH"),
        (0x0108, "DCR A"),
        (0x0109, "JNZ 0105H"),
        (0x010C, "RST 1"),
        (0x010D, "HLT"),
    ]
    assert out[0].data == bytes([0x31, 0x00, 0x00]) and out[0].hex == "31 00 00"
    assert [line.size for line in out] == [3, 2, 3, 1, 3, 1, 1]


def test_labels_name_addresses_and_targets(program):
    labels = disasm.code_labels(program)
    assert labels == {0x0100: "START", 0x0105: "LOOP", 0x010E: "PRINT", 0x0114: "TEXT"}
    out = disasm.lines(reader(program), 0x0105, 5, labels)
    assert out[0].label == "LOOP" and out[0].text == "CALL PRINT"
    assert out[2].text == "JNZ LOOP"
    assert out[3].text == "RST 1"  # RST keeps its number, even if a label sits at 0008H
    assert out[1].label is None


def test_code_labels_skip_equ_names():
    program = assemble("PORT EQU 01H\n ORG 0\nHERE: OUT PORT\n")
    assert disasm.code_labels(program) == {0: "HERE"}


@pytest.mark.parametrize(("address", "goes"), [
    (0x0105, 0x010E),  # CALL
    (0x0109, 0x0105),  # JNZ
    (0x010C, 0x0008),  # RST 1
    (0x0110, 0x010E),  # CZ
    (0x0108, None),    # DCR A
    (0x0113, None),    # RET
    (0x0100, None),    # LXI: a 16-bit operand, but data, not a place to go
])
def test_target(program, address, goes):
    assert disasm.target(reader(program), address) == goes


def test_every_call_and_rst_is_a_call_and_nothing_else_is():
    calls = {op.code for op in OPCODES if disasm.is_call(lambda a, c=op.code: c, 0)}
    names = {OPCODES[code].name for code in calls}
    assert names == {"CALL", "CNZ", "CZ", "CNC", "CC", "CPO", "CPE", "CP", "CM", "RST"}
    assert len(calls) == 4 + 8 + 8  # CALL and its 3 undocumented copies, 8 Ccc, 8 RST


def test_around_finds_the_instructions_before_pc(program):
    read = reader(program)
    out = disasm.around(read, 0x0109, before=3, after=2)
    assert [line.address for line in out] == [0x0103, 0x0105, 0x0108, 0x0109, 0x010C, 0x010D]


def test_around_stops_at_0000h():
    read = assemble(" ORG 0\n NOP\n NOP\n HLT\n").memory.get
    out = disasm.around(lambda a: read(a, 0), 0x0001, before=5, after=0)
    assert [line.address for line in out] == [0x0000, 0x0001]
    out = disasm.around(lambda a: read(a, 0), 0x0000, before=5, after=1)
    assert [line.address for line in out] == [0x0000, 0x0001]


def test_around_resyncs_after_data_using_labels():
    # Before NEXT the bytes 3EH 01H could be "MVI A,01H" or the end of the LXI's operand,
    # and the 21H before them could start an LXI H. The label says where code starts.
    program = assemble(" ORG 0\n LXI H,3E21H\nNEXT: MVI A,01H\n HLT\n")
    read = reader(program)
    labels = disasm.code_labels(program)
    out = disasm.around(read, 0x0005, before=4, after=0, labels=labels)
    assert [(line.address, line.text) for line in out] == [
        (0x0000, "LXI H,3E21H"), (0x0003, "MVI A,01H"), (0x0005, "HLT")]


def test_the_os_rom_reads_back_as_its_source():
    """Every instruction the assembler made for the OS ROM disassembles to itself."""
    root = Path(__file__).parent.parent / "os8080"
    program = assemble((root / "boot.asm").read_text(encoding="latin-1"), root / "boot.asm")
    read = reader(program)
    checked = 0
    for entry in program.listing:
        if entry.address is None or not entry.data or entry.line.op in ("DB", "DW", "DS", "ORG"):
            continue
        out = disasm.line(read, entry.address)
        assert out.data == entry.data, entry.line.text
        assert out.text.split()[0] == entry.line.op, entry.line.text
        checked += 1
    assert checked > 500


def test_data_addresses_are_named_too_but_not_lxi_or_rst():
    program = assemble(""" ORG 0
START:  LXI     H,VALUE
        LHLD    VALUE
        STA     VALUE
        LXI     SP,START
        RST     1
        JMP     START
VALUE:  DW      1234H
""")
    labels = disasm.code_labels(program)
    texts = [line.text for line in disasm.lines(reader(program), 0, 6, labels)]
    assert texts == ["LXI H,0010H", "LHLD VALUE", "STA VALUE", "LXI SP,0000H", "RST 1", "JMP START"]
