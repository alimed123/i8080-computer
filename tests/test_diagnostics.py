"""The official 8080 test programs, run under our fake CP/M (cpu8080/cpm.py).

These were written by other people and check the CPU against real 8080 behaviour.
The .COM files and their sources are in tests/roms (see SOURCE.txt there).

CPUTEST takes several minutes, so it only runs when asked:
    $env:CPU8080_SLOW_TESTS = "1"; python -m pytest tests/test_diagnostics.py
"""

import os
from pathlib import Path

import pytest

from cpu8080 import cpm

ROMS = Path(__file__).parent / "roms"
slow = pytest.mark.skipif(os.environ.get("CPU8080_SLOW_TESTS") != "1",
                          reason="takes minutes; set CPU8080_SLOW_TESTS=1 to run")


def run_rom(name: str, max_cycles: int) -> cpm.CpmResult:
    result = cpm.run((ROMS / name).read_bytes(), max_cycles=max_cycles)
    assert result.finished, f"{name} did not exit within {max_cycles:,} T-states:\n{result.output}"
    return result


def test_8080pre():
    # An early failure exits silently, so check for the success message itself.
    result = run_rom("8080PRE.COM", max_cycles=1_000_000)
    assert "8080 Preliminary tests complete" in result.output


def test_tst8080():
    result = run_rom("TST8080.COM", max_cycles=1_000_000)
    assert "CPU IS OPERATIONAL" in result.output
    assert "FAILED" not in result.output


@slow
def test_cputest():
    result = run_rom("CPUTEST.COM", max_cycles=1_000_000_000)
    assert "CPU TESTS OK" in result.output


# --- The fake CP/M itself --------------------------------------------------------------


def test_fake_cpm_prints_and_exits():
    program = bytes([
        0x11, 0x12, 0x01,  # 0100  LXI D,0112H  the message
        0x0E, 0x09,        # 0103  MVI C,9      print string
        0xCD, 0x05, 0x00,  # 0105  CALL 0005H
        0x1E, 0x21,        # 0108  MVI E,'!'
        0x0E, 0x02,        # 010A  MVI C,2      print character
        0xCD, 0x05, 0x00,  # 010C  CALL 0005H
        0xC3, 0x00, 0x00,  # 010F  JMP 0000H    warm boot
        *b"Hi$",           # 0112  the message
    ])
    result = cpm.run(program, max_cycles=10_000)
    assert (result.output, result.finished) == ("Hi!", True)


def test_fake_cpm_program_can_exit_with_ret():
    result = cpm.run(bytes([0xC9]), max_cycles=1_000)  # RET
    assert (result.output, result.finished) == ("", True)


def test_unknown_bdos_function_does_nothing():
    program = bytes([0x0E, 0x0B,          # MVI C,11   (console status: not supported)
                     0xCD, 0x05, 0x00,    # CALL 0005H
                     0xC3, 0x00, 0x00])   # JMP 0000H
    result = cpm.run(program, max_cycles=10_000)
    assert (result.output, result.finished) == ("", True)