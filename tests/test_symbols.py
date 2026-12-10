"""Symbol files: the labels of an assembled program, written by python -m asm8080 -s."""

import pytest

from asm8080 import assemble, format_symbols, label_addresses, parse_symbols
from asm8080.__main__ import main
from fs8080.starter import FILES, PROGRAM_START, starter_files, starter_symbols

SOURCE = """
PORT    EQU     01H
        ORG     2100H
START:  MVI     A,'H'
LOOP:   OUT     PORT
        JMP     LOOP
HERE:
THERE:  NOP
TEXT:   DB      'hi',0
"""


def test_only_labels_count_and_the_first_name_at_an_address_wins():
    assert label_addresses(assemble(SOURCE)) == {
        0x2100: "START", 0x2102: "LOOP", 0x2107: "HERE", 0x2108: "TEXT"}


def test_symbol_file_format_and_round_trip():
    text = format_symbols(assemble(SOURCE))
    assert text == "2100 START\n2102 LOOP\n2107 HERE\n2108 TEXT\n"
    assert parse_symbols(text) == label_addresses(assemble(SOURCE))


def test_parse_symbols_skips_comments_and_says_where_it_is_wrong():
    assert parse_symbols("; map\n\n2100 A ; first\n 0043   PUTS\n") == {0x2100: "A", 0x43: "PUTS"}
    with pytest.raises(ValueError, match="line 2"):
        parse_symbols("2100 A\n2102\n")
    with pytest.raises(ValueError, match="line 1"):
        parse_symbols("XYZ A\n")


def test_command_line_writes_a_symbol_file(tmp_path, capsys):
    source = tmp_path / "prog.asm"
    source.write_text(SOURCE)
    assert main([str(source), "-s", str(tmp_path / "prog.sym")]) == 0
    assert (tmp_path / "prog.sym").read_text() == "2100 START\n2102 LOOP\n2107 HERE\n2108 TEXT\n"
    assert (tmp_path / "prog.bin").exists()


def test_the_starter_disk_programs_have_symbols():
    symbols = starter_symbols()
    assert set(symbols) == {name for name in starter_files() if name.endswith(".COM")}
    assert "LOOP" in symbols["CLOCK.COM"].values() and "SLEEP" in symbols["CLOCK.COM"].values()
    assert "NEXTP" in symbols["PRIMES.COM"].values()
    for name, labels in symbols.items():
        assert all(PROGRAM_START <= address < 0xE000 for address in labels), name
        program = assemble((FILES / name.replace(".COM", ".ASM")).read_text())
        assert labels == label_addresses(program)
