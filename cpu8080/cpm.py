"""Run CP/M programs (.COM files) on the CPU, with a tiny fake CP/M.

The official 8080 test programs were written for the CP/M operating system. A CP/M
program is loaded at 0100H and calls the operating system ("BDOS") at 0005H with a
function number in C. The test programs use only two functions:

    C = 2   print the character in E
    C = 9   print the string at DE, up to a '$'

They exit by jumping to 0000H ("warm boot").

Our fake CP/M is a few bytes of real 8080 code, so the CPU runs it like any other
code and prints through the console port. Memory is all RAM, as on a CP/M machine.

    0000H   HLT          warm boot: stop
    0005H   JMP FE00H    BDOS entry. Programs also read 0006H to find the top of memory.
    FE00H   the BDOS routine below

    python -m cpu8080.cpm tests/roms/TST8080.COM
    python -m cpu8080.cpm myprogram.asm      (assembled first; it must start with ORG 100H)
"""

import argparse
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from .computer import Computer, raw_stdout

PROGRAM_START = 0x0100
BDOS_ENTRY = 0x0005
BDOS_ADDRESS = 0xFE00

BDOS_CODE = bytes([
    0x79,              # FE00  MOV A,C          function number
    0xFE, 0x02,        # FE01  CPI 02H
    0xCA, 0x13, 0xFE,  # FE03  JZ  PRINT_CHAR
    0xFE, 0x09,        # FE06  CPI 09H
    0xC0,              # FE08  RNZ              any other function: do nothing
    0x1A,              # FE09  PRINT_STRING: LDAX D
    0xFE, 0x24,        # FE0A  CPI '$'
    0xC8,              # FE0C  RZ
    0xD3, 0x01,        # FE0D  OUT 01H          console data port
    0x13,              # FE0F  INX D
    0xC3, 0x09, 0xFE,  # FE10  JMP PRINT_STRING
    0x7B,              # FE13  PRINT_CHAR: MOV A,E
    0xD3, 0x01,        # FE14  OUT 01H
    0xC9,              # FE16  RET
])


@dataclass
class CpmResult:
    output: str
    cycles: int
    instructions: int
    finished: bool  # True if the program exited through 0000H (warm boot)


def load(program: bytes) -> Computer:
    """A computer with all-RAM memory, the fake CP/M, and the program ready to start at 0100H."""
    computer = Computer(rom_size=0)
    bus = computer.bus
    bus.load(0x0000, bytes([0x76]))                                      # HLT
    bus.load(BDOS_ENTRY, bytes([0xC3, BDOS_ADDRESS & 0xFF, BDOS_ADDRESS >> 8]))  # JMP BDOS
    bus.load(BDOS_ADDRESS, BDOS_CODE)
    bus.load(PROGRAM_START, program)
    regs = computer.cpu.datapath.regs
    regs.write16("PC", PROGRAM_START)
    # Like CP/M: the stack sits below the BDOS, holding a return address of 0000H,
    # so a program can also exit with RET.
    regs.write16("SP", BDOS_ADDRESS - 2)
    return computer


def _echo(text: str) -> None:
    sys.stdout.write(text)
    sys.stdout.flush()


def run(program: bytes, max_cycles: int | None = None, echo: bool = False) -> CpmResult:
    """Run until the program exits (or max_cycles T-states). With echo, print output as it comes."""
    computer = load(program)
    result = computer.run(max_cycles, on_output=_echo if echo else None)
    return CpmResult(computer.console.text, result.cycles, result.instructions, result.halted)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m cpu8080.cpm", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("program", type=Path, help="a CP/M .COM file, or an .asm source")
    parser.add_argument("--max-cycles", type=int, default=None, help="stop after this many T-states")
    args = parser.parse_args(argv)

    if args.program.suffix.lower() == ".asm":
        from asm8080 import AssemblyError, assemble_file
        try:
            origin, program = assemble_file(args.program).image()
        except AssemblyError as error:
            sys.exit(f"{args.program}: {len(error.errors)} error(s)\n" + "\n".join(error.errors))
        if origin != PROGRAM_START:
            sys.exit(f"{args.program}: a CP/M program must start at 0100H (ORG 100H), not {origin:04X}H")
    else:
        program = args.program.read_bytes()

    raw_stdout()
    start = time.perf_counter()
    result = run(program, args.max_cycles, echo=True)
    seconds = time.perf_counter() - start
    status = "exited normally" if result.finished else "stopped (cycle limit)"
    print(f"\n\n[{status}: {result.instructions:,} instructions, {result.cycles:,} T-states, "
          f"{seconds:.1f} s, {result.cycles / seconds / 1e6:.2f} million T-states/s]")


if __name__ == "__main__":
    main()
