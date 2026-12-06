"""The OS shell: type commands at the prompt and check what the OS answers."""

from pathlib import Path

import pytest

from cpu8080.computer import Computer, rom_from_file

ROM = rom_from_file(Path(__file__).parent.parent / "os8080" / "boot.asm")
PROMPT = "> "


@pytest.fixture
def machine() -> Computer:
    computer = Computer(ROM)
    computer.run(max_cycles=1_000_000, until_idle=True)  # boot, up to the first prompt
    return computer


def type_line(machine: Computer, keys: str) -> str:
    """Type `keys` and Enter at the prompt. Returns the OS's answer: everything printed
    after the echoed line, up to (not including) the next prompt."""
    before = len(machine.console.output)
    machine.console.keys.extend(keys.encode("latin-1") + b"\r")
    result = machine.run(max_cycles=5_000_000, until_idle=True)
    assert not result.halted and not machine.console.keys, "the OS did not come back to the prompt"
    printed = machine.console.output[before:].decode("latin-1").replace("\r", "")
    assert printed.endswith("\n" + PROMPT), printed
    echoed, _, answer = printed[:-len(PROMPT)].partition("\n")
    return answer


def lines(answer: str) -> list[str]:
    return answer.splitlines()


def test_help_lists_every_command(machine):
    answer = type_line(machine, "help")
    for command in ("HELP", "MEM addr", "SET addr", "GO addr", "SUM n"):
        assert f"  {command}" in answer


@pytest.mark.parametrize(("n", "total"), [(1, 1), (3, 6), (10, 55), (100, 5050), (361, 65341)])
def test_sum(machine, n, total):
    assert type_line(machine, f"sum {n}") == f"Sum of 1 to {n} = {total}\n"


@pytest.mark.parametrize("arguments", ["0", "362", "70000", "abc", ""])
def test_sum_rejects_bad_numbers(machine, arguments):
    assert type_line(machine, f"sum {arguments}") == "SUM needs a number from 1 to 361\n"


def test_too_much_after_a_command(machine):
    assert type_line(machine, "sum 10 20") == "Too much after the command\n"
    assert type_line(machine, "mem 20G0") == "Too much after the command\n"


def test_commands_ignore_case_and_extra_spaces(machine):
    assert type_line(machine, "   SuM    7   ") == "Sum of 1 to 7 = 28\n"


def test_mem_shows_rom_bytes(machine):
    shown = lines(type_line(machine, "mem 0"))
    assert len(shown) == 4
    assert shown[0] == "0000: " + " ".join(f"{b:02X}" for b in ROM[:16])
    assert [line[:5] for line in shown] == ["0000:", "0010:", "0020:", "0030:"]


def test_mem_wraps_at_the_end_of_memory(machine):
    shown = lines(type_line(machine, "mem fff0"))
    assert [line[:5] for line in shown] == ["FFF0:", "0000:", "0010:", "0020:"]


def test_set_then_mem(machine):
    assert type_line(machine, "set 2100 de ad be ef") == "OK\n"
    assert lines(type_line(machine, "mem 2100"))[0].startswith("2100: DE AD BE EF 00")


def test_set_cannot_change_the_rom(machine):
    assert type_line(machine, "set 0 ff") == "OK\n"  # the CPU writes, but ROM ignores it
    assert lines(type_line(machine, "mem 0"))[0].startswith("0000: C3")


@pytest.mark.parametrize(("arguments", "error"), [
    ("", "Expected a hex number"),
    ("2100 100", "A byte must be 00 to FF"),
    ("2100 1,2", "Expected a hex number"),
    ("zz 1", "Expected a hex number"),
])
def test_set_errors(machine, arguments, error):
    assert type_line(machine, f"set {arguments}") == f"{error}\n"


def test_go_runs_a_program_typed_in_by_hand(machine):
    # MVI A,'A' / CALL 0040H (the PUTCHAR system call) / RET
    type_line(machine, "set 2100 3E 41 CD 40 00 C9")
    assert type_line(machine, "go 2100") == "A\n"


def test_go_program_using_putdec(machine):
    # LXI H,1234 / CALL 0046H (PUTDEC) / RET
    type_line(machine, "set 2100 21 D2 04 CD 46 00 C9")
    assert type_line(machine, "go 2100") == "1234\n"


def test_unknown_command(machine):
    assert type_line(machine, "foo bar") == "Unknown command: FOO (type HELP)\n"


def test_empty_line_just_prompts_again(machine):
    assert type_line(machine, "") == ""
    assert type_line(machine, "     ") == ""


def test_backspace_edits_the_line(machine):
    assert type_line(machine, "sux\b\bum 3") == "Sum of 1 to 3 = 6\n"
    assert type_line(machine, "\b\b\x7fsum 2") == "Sum of 1 to 2 = 3\n"  # nothing to delete: ignored


def test_backspace_rubs_out_on_screen(machine):
    before = len(machine.console.output)
    machine.console.keys.extend(b"ab\b")
    machine.run(max_cycles=1_000_000, until_idle=True)
    assert machine.console.output[before:] == b"ab\b \b"


def test_long_lines_are_cut_at_40_characters(machine):
    assert type_line(machine, "x" * 50) == f"Unknown command: {'X' * 40} (type HELP)\n"


def test_control_characters_are_ignored(machine):
    assert type_line(machine, "s\x01u\x1bm 4") == "Sum of 1 to 4 = 10\n"
