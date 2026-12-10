"""Assemble a file from the command line.

    python -m asm8080 program.asm            writes program.bin
    python -m asm8080 program.asm -l         also prints the listing
    python -m asm8080 program.asm -o rom.bin
    python -m asm8080 program.asm -s program.sym     also write the labels (for debuggers)
"""

import argparse
import sys
from pathlib import Path

from .assembler import AssemblyError, assemble_file, format_listing
from .symbols import format_symbols


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m asm8080", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", type=Path, help="assembly source file")
    parser.add_argument("-o", "--output", type=Path, help="binary output (default: source name with .bin)")
    parser.add_argument("-l", "--list", action="store_true", help="print the listing")
    parser.add_argument("-s", "--symbols", type=Path, help="write the labels to this symbol file (ADDRESS NAME per line)")
    args = parser.parse_args(argv)

    try:
        program = assemble_file(args.source)
    except AssemblyError as error:
        print(f"{args.source}: {len(error.errors)} error(s)", file=sys.stderr)
        for message in error.errors:
            print(message, file=sys.stderr)
        return 1
    if args.list:
        print(format_listing(program))
        print()
    start, image = program.image()
    output = args.output or args.source.with_suffix(".bin")
    output.write_bytes(image)
    if args.symbols:
        args.symbols.write_text(format_symbols(program))
    end = (start + len(image) - 1) & 0xFFFF
    print(f"{args.source}: {len(image)} bytes, {start:04X}H-{end:04X}H -> {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
