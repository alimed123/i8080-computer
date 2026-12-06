# Third-party notices

The MIT license in [LICENSE](LICENSE) covers the original code in this repository
(`cpu8080/`, `asm8080/`, `fs8080/`, `gui8080/`, `os8080/`, `tools/`, `tests/*.py`, `docs/`,
`examples/`).

## 8080 CPU test programs (`tests/roms/`)

The files in [`tests/roms/`](tests/roms) were **not written by this project's author**.
They are classic public 8080 diagnostics that are distributed freely in the CP/M community,
and they are included here, unmodified, only so the CPU can be checked against them
(`tests/test_diagnostics.py`, `tests/test_assembler.py`). They are **not** covered by this
repository's MIT license; they stay under their original authors' terms, and no license
file accompanies them upstream. If you are a rights holder and want a file removed, please
open an issue.

They were downloaded on 2026-10-12 from
<https://github.com/superzazu/8080/tree/master/cpu_tests> (each file's git blob hash was
checked against GitHub's; see also [`tests/roms/SOURCE.txt`](tests/roms/SOURCE.txt) and
[`tests/roms/README.TXT`](tests/roms/README.TXT), the original description).

| File | What it is | Credit |
|---|---|---|
| `TST8080.COM`, `TST8080.ASM` | 8080/8085 CPU diagnostic | Microcosm Associates, 1980 (Kelly Smith); updated by Mike Douglas, 2012 |
| `8080PRE.COM`, `8080PRE.MAC` | Preliminary test for the exerciser | Ian Bartholomew and Frank Cringle |
| `8080EXM.COM`, `8080EXM.MAC` | Full 8080 instruction exerciser ("M"odified, with the correct CRCs) | Ian Bartholomew and Frank Cringle |
| `CPUTEST.COM` | CPU test from the Diagnostic II suite | SuperSoft Associates |

## Reference material

The design follows Intel's *8080 Microcomputer Systems User's Manual* (1975) and
*8080/8085 Assembly Language Programming Manual*. No Intel code or text is included.
"Intel" and "8080" are trademarks of Intel Corporation; this project is not affiliated with
or endorsed by Intel.
