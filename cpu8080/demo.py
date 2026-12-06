"""Run a short hand-assembled program and show what every instruction did.

    python -m cpu8080.demo                       the built-in example, every T-state
    python -m cpu8080.demo 3E 05 47 76           your own program (hex bytes, loaded at 0000H)
    python -m cpu8080.demo --asm hello.asm       assemble a source file and run it
    python -m cpu8080.demo --brief ...           one line per instruction
"""

import argparse
from pathlib import Path

from asm8080 import AssemblyError, assemble_file

from .bus import Bus
from .cpu import CPU
from .datapath import Datapath
from .explain import changes, explain, format_flags, snapshot
from .opcodes import disassemble

PROGRAM = bytes([
    0x31, 0x00, 0x00,  # 0000  LXI SP,0000H  stack at the top of RAM
    0x21, 0x00, 0x20,  # 0003  LXI H,2000H   HL points to a RAM byte
    0x36, 0x03,        # 0006  MVI M,03H     [2000H] = 3
    0x3E, 0x05,        # 0008  MVI A,05H
    0x86,              # 000A  ADD M         A = 5 + 3
    0xCD, 0x10, 0x00,  # 000B  CALL 0010H
    0x76,              # 000E  HLT
    0x00,              # 000F  NOP           (never reached)
    0x47,              # 0010  MOV B,A       subroutine: copy A to B
    0xC9,              # 0011  RET
])

MAX_INSTRUCTIONS = 1000  # stop a program that never reaches HLT


def format_registers(dp: Datapath) -> str:
    r = dp.regs
    return (f"A={dp.a:02X} B={r.read8('B'):02X} C={r.read8('C'):02X} "
            f"D={r.read8('D'):02X} E={r.read8('E'):02X} H={r.read8('H'):02X} "
            f"L={r.read8('L'):02X} SP={r.read16('SP'):04X} PC={r.read16('PC'):04X} "
            f"flags={format_flags(dp.f)}")


def hex_byte(text: str) -> int:
    value = int(text, 16)
    if not 0 <= value <= 0xFF:
        raise ValueError(text)
    return value


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m cpu8080.demo", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("bytes", nargs="*", type=hex_byte, metavar="HEX",
                        help="program bytes in hex, loaded at 0000H (default: built-in example)")
    parser.add_argument("--asm", type=Path, metavar="FILE", help="assemble FILE and run it")
    parser.add_argument("-b", "--brief", action="store_true",
                        help="one line per instruction instead of every T-state")
    args = parser.parse_args(argv)
    if args.asm and args.bytes:
        parser.error("give either HEX bytes or --asm FILE, not both")

    bus = Bus()
    cpu = CPU(bus)
    if args.asm:
        try:
            program = assemble_file(args.asm)
        except AssemblyError as error:
            print(f"{args.asm}: {len(error.errors)} error(s)")
            print("\n".join(error.errors))
            return
        for address, byte in program.memory.items():
            bus.memory[address] = byte
        cpu.datapath.regs.write16("PC", program.start)
    else:
        bus.load(0x0000, bytes(args.bytes) if args.bytes else PROGRAM)
    read = bus.memory.__getitem__
    if args.brief:
        print(f"{'addr':<6}{'bytes':<10}{'instruction':<15}{'what it does':<34}result")
    else:
        print("legend: M=machine cycle  T=T-state  addr=address bus  bus=strobe  data=data bus")
    for count in range(MAX_INSTRUCTIONS + 1):
        if cpu.halted:
            break
        if count == MAX_INSTRUCTIONS:
            print(f"\nStopped after {MAX_INSTRUCTIONS} instructions without reaching HLT.")
            return
        pc = cpu.datapath.regs.read16("PC")
        text, size = disassemble(read, pc)
        raw = " ".join(f"{read((pc + i) & 0xFFFF):02X}" for i in range(size))
        meaning = explain(read, pc)
        before = snapshot(cpu)
        ticks = cpu.step_instruction()
        changed = changes(before, snapshot(cpu), ticks)
        if args.brief:
            print(f"{pc:04X}  {raw:<10}{text:<15}{meaning:<34}{changed}")
            continue
        print(f"\n{pc:04X}  {raw:<10}{text:<15}; {meaning}")
        for tick in ticks:
            print(f"  {tick}")
        print(f"  => {changed}")
        print(f"     {format_registers(cpu.datapath)}")
    print(f"\nHalted after {cpu.cycles} T-states.")
    if bus.console.output:
        print(f"Console output: {bus.console.text!r}")


if __name__ == "__main__":
    main()
