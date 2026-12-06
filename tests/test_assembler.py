"""Assembler tests.

The strongest check: TST8080.ASM, written in 1980, must assemble to exactly the bytes of
the official TST8080.COM.
"""

from pathlib import Path

import pytest

from asm8080 import AssemblyError, assemble, assemble_file, format_listing
from asm8080.__main__ import main as asm_main
from asm8080.expressions import ExpressionError, evaluate
from cpu8080 import demo
from cpu8080.bus import Bus
from cpu8080.cpu import CPU
from cpu8080.opcodes import OPCODES, disassemble

ROMS = Path(__file__).parent / "roms"
HELLO = Path(__file__).parent / "programs" / "hello.asm"  # prints a message and halts


def code(source: str) -> bytes:
    """Assemble and return the bytes from the lowest address."""
    return assemble(source).image()[1]


def errors(source: str) -> list[str]:
    with pytest.raises(AssemblyError) as caught:
        assemble(source)
    return caught.value.errors


# --- Against real software ----------------------------------------------------------


def test_tst8080_source_gives_the_official_binary():
    program = assemble((ROMS / "TST8080.ASM").read_text(encoding="latin-1"))
    start, image = program.image()
    official = (ROMS / "TST8080.COM").read_bytes()
    assert start == 0x0100
    assert image == official[:len(image)]
    assert set(official[len(image):]) <= {0}  # the rest of the file is padding


@pytest.mark.parametrize("op", [op for op in OPCODES if op.documented], ids=lambda op: op.mnemonic)
def test_every_instruction_round_trips_through_the_disassembler(op):
    original = bytes([op.code, 0x34, 0x12][:op.size])
    text, _ = disassemble(lambda a: original[a], 0)
    assert code(f"  {text}") == original


# --- Numbers and expressions ---------------------------------------------------------


def no_symbols(name: str) -> int:
    raise ExpressionError(f"undefined symbol: {name}")


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("255", 255), ("255D", 255), ("0FFH", 255), ("0ffh", 255), ("11111111B", 255),
        ("377O", 255), ("377Q", 255), ("'A'", 0x41), ("'AB'", 0x4142), ("''''", 0x27),
        ("2+3*4", 14), ("(2+3)*4", 20), ("10/3", 3), ("10 MOD 3", 1), ("1 SHL 4", 16),
        ("80H SHR 3", 0x10), ("HIGH 1234H", 0x12), ("LOW 1234H", 0x34), ("NOT 0", 0xFFFF),
        ("-1", 0xFFFF), ("0F0H AND 3CH", 0x30), ("0F0H OR 0FH", 0xFF), ("0FFH XOR 0FH", 0xF0),
        ("1 OR 2 AND 3", 3), ("NOT 1 + 1", 0xFFFD), ("0 - 1", 0xFFFF), ("$ + 2", 0x102),
        ("0FFFFH + 1", 0),
    ],
)
def test_expressions(text, value):
    assert evaluate(text, no_symbols, here=0x100) == value


@pytest.mark.parametrize("text", ["", "12G", "0FFH +", "(1", "1 / 0", "10000H", "'ABC'", "1 2"])
def test_bad_expressions(text):
    with pytest.raises(ExpressionError):
        evaluate(text, no_symbols)


# --- Labels, symbols, directives -----------------------------------------------------


def test_labels_with_and_without_colons_and_forward_references():
    source = """
        JMP  NEXT
SKIP    NOP
NEXT:   JMP  SKIP
   LATER: JMP LATER
"""
    assert code(source) == bytes([0xC3, 0x04, 0x00, 0x00, 0xC3, 0x03, 0x00, 0xC3, 0x07, 0x00])


def test_label_alone_on_a_line():
    program = assemble("START:\n  NOP\nEND_:\n")
    assert program.symbols == {"START": 0, "END_": 1}


def test_equ_and_set():
    source = """
PORT    EQU   10H
        OUT   PORT
COUNT   SET   1
        MVI   A,COUNT
COUNT   SET   COUNT+1
        MVI   A,COUNT
"""
    assert code(source) == bytes([0xD3, 0x10, 0x3E, 0x01, 0x3E, 0x02])


def test_db_dw_ds_org():
    source = """
        ORG  1000H
        DB   'Hi, ;there', 0DH, 0AH, 'it''s'
        DW   1234H, $
        DS   2
        DB   0FFH
"""
    program = assemble(source)
    start, image = program.image()
    assert start == 0x1000
    # $ is the address where the DW statement starts (1010H), not where the item goes.
    assert image == b"Hi, ;there\r\nit's" + bytes([0x34, 0x12, 0x10, 0x10, 0x00, 0x00, 0xFF])


def test_end_sets_the_start_address_and_stops_reading():
    program = assemble("  ORG 100H\n  NOP\nGO: HLT\n  END GO\n  this is not read\n")
    assert program.start == 0x0101


def test_lowercase_source():
    assert code("start: mvi a,0ffh\n  jmp start\n") == bytes([0x3E, 0xFF, 0xC3, 0x00, 0x00])


def test_register_operands():
    assert code("  MOV M,A\n  LXI SP,0\n  PUSH PSW\n  LDAX D\n  RST 7\n") == bytes(
        [0x77, 0x31, 0x00, 0x00, 0xF5, 0x1A, 0xFF])


def test_negative_byte_values():
    assert code("  MVI A,-1\n  ADI -2\n") == bytes([0x3E, 0xFF, 0xC6, 0xFE])


# --- Included files ------------------------------------------------------------------


def test_include_puts_the_files_lines_in_its_place(tmp_path):
    (tmp_path / "main.asm").write_text("  ORG 100H\n  JMP LATER\n  INCLUDE part.asm\nLATER: HLT\n")
    (tmp_path / "part.asm").write_text("PORT EQU 7\nHERE: OUT PORT\n  JMP HERE\n")
    program = assemble_file(tmp_path / "main.asm")
    assert program.image() == (0x100, bytes([0xC3, 0x08, 0x01, 0xD3, 0x07, 0xC3, 0x03, 0x01, 0x76]))
    assert program.symbols["HERE"] == 0x103
    listing = format_listing(program, show_symbols=False).splitlines()
    assert listing[2].strip() == "INCLUDE part.asm"  # no address: it makes no bytes itself
    assert listing[4].startswith("0103  D3 07         HERE: OUT PORT")


def test_include_is_found_next_to_the_file_that_includes_it(tmp_path):
    (tmp_path / "lib").mkdir()
    (tmp_path / "main.asm").write_text("  INCLUDE 'lib/outer.asm'\n")
    (tmp_path / "lib" / "outer.asm").write_text("  NOP\n  INCLUDE \"inner.asm\"\n")
    (tmp_path / "lib" / "inner.asm").write_text("  HLT\n")
    assert assemble_file(tmp_path / "main.asm").image()[1] == bytes([0x00, 0x76])


def test_errors_say_which_file(tmp_path):
    (tmp_path / "main.asm").write_text("  NOP\n  INCLUDE part.asm\n  JMP NOWHERE\n")
    (tmp_path / "part.asm").write_text("  NOP\n  MOV A\n")
    with pytest.raises(AssemblyError) as caught:
        assemble_file(tmp_path / "main.asm")
    assert [e.split(":")[0] for e in caught.value.errors] == ["part.asm line 2", "main.asm line 3"]
    assert caught.value.errors[1].startswith("main.asm line 3: undefined symbol: NOWHERE")


@pytest.mark.parametrize(
    ("files", "message"),
    [
        ({"main.asm": "  INCLUDE gone.asm\n"}, "main.asm line 1: cannot read gone.asm"),
        ({"main.asm": "  INCLUDE main.asm\n"}, "main.asm line 1: main.asm would include itself"),
        ({"main.asm": "  INCLUDE a.asm\n", "a.asm": "  INCLUDE main.asm\n"},
         "a.asm line 1: main.asm would include itself"),
        ({"main.asm": "X: INCLUDE a.asm\n", "a.asm": ""}, "main.asm line 1: INCLUDE cannot have a label"),
        ({"main.asm": "  INCLUDE\n"}, "main.asm line 1: INCLUDE needs 1 operand(s), got 0"),
    ],
)
def test_include_errors(tmp_path, files, message):
    for name, text in files.items():
        (tmp_path / name).write_text(text)
    with pytest.raises(AssemblyError) as caught:
        assemble_file(tmp_path / "main.asm")
    assert any(e.startswith(message) for e in caught.value.errors), caught.value.errors


def test_include_in_text_looks_in_the_current_directory(tmp_path, monkeypatch):
    (tmp_path / "part.asm").write_text("  HLT\n")
    monkeypatch.chdir(tmp_path)
    assert code("  INCLUDE part.asm\n") == bytes([0x76])


# --- Errors --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("source", "message"),
    [
        ("  JMP NOWHERE", "line 1: undefined symbol: NOWHERE"),
        ("X: NOP\nX: NOP", "line 2: X is already defined"),
        ("  FOO A,B", "line 1: unknown instruction: FOO"),
        ("  MOV A,X", "line 1: invalid operands for MOV: A, X"),
        ("  MOV A", "line 1: MOV needs 2 operand(s), got 1"),
        ("  MVI A,256", "line 1: value does not fit in 8 bits: 256"),
        ("  MVI A,B", "line 1: B is a register, but a number is needed here"),
        ("  RST 8", "line 1: RST needs a number from 0 to 7, got 8"),
        ("B: NOP", "line 1: B is a reserved word"),
        ("X EQU Y\nY EQU 1", "line 1: undefined symbol: Y"),
        ("  EQU 5", "line 1: EQU needs a name"),
    ],
)
def test_error_messages(source, message):
    assert any(e.startswith(message) for e in errors(source)), errors(source)


def test_all_errors_are_reported_at_once():
    found = errors("  JMP A1\n  NOP\n  JMP A2\n")
    assert [e.split(":")[0] for e in found] == ["line 1", "line 3"]


# --- Listing and tools ---------------------------------------------------------------


def test_listing():
    listing = format_listing(assemble("PORT EQU 1\n  ORG 10H\nGO: MVI A,'X'\n  OUT PORT\n"))
    assert " =0001" in listing
    assert "0010  3E 58         GO: MVI A,'X'" in listing
    assert "0012  D3 01" in listing
    assert "  GO           0010" in listing


def test_assembled_program_runs():
    program = assemble(HELLO.read_text())
    bus = Bus()
    for address, byte in program.memory.items():
        bus.memory[address] = byte
    cpu = CPU(bus)
    while not cpu.halted:
        cpu.step_instruction()
    assert bus.console.text == "HELLO, 8080!"


def test_command_line(tmp_path, capsys):
    source = tmp_path / "prog.asm"
    source.write_text("  ORG 100H\n  MVI A,1\n  HLT\n")
    assert asm_main([str(source)]) == 0
    assert (tmp_path / "prog.bin").read_bytes() == bytes([0x3E, 0x01, 0x76])
    assert "3 bytes, 0100H-0102H" in capsys.readouterr().out
    source.write_text("  JMP NOWHERE\n")
    assert asm_main([str(source)]) == 1
    assert "undefined symbol: NOWHERE" in capsys.readouterr().err


def test_demo_runs_an_asm_file(capsys):
    demo.main(["--brief", "--asm", str(HELLO)])
    assert "Console output: 'HELLO, 8080!'" in capsys.readouterr().out
