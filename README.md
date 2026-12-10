# cpu8080 — an Intel 8080, from microcode to operating system

[![Try it in your browser](https://img.shields.io/badge/%E2%96%B6%20try%20it-in%20your%20browser-7ee2a8)](https://alimed123.github.io/i8080-computer/)
[![CI](https://github.com/alimed123/i8080-computer/actions/workflows/ci.yml/badge.svg)](https://github.com/alimed123/i8080-computer/actions/workflows/ci.yml)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)
![No runtime dependencies](https://img.shields.io/badge/runtime%20dependencies-none-brightgreen)
[![Pages](https://github.com/alimed123/i8080-computer/actions/workflows/pages.yml/badge.svg)](https://github.com/alimed123/i8080-computer/actions/workflows/pages.yml)

**▶ [Try it in your browser](https://alimed123.github.io/i8080-computer/)**: boot the OS, type `DIR`, `HI`
or `FILES`, edit a file, watch `LIFE` run, and pause the CPU to step through the OS in the
[debugger](#the-debugger), all on the real emulator running in your browser. There is nothing to install.

A complete tiny computer, built bottom-up in Python and 8080 assembly:

- a **clock-accurate Intel 8080** whose control unit is a **microcode table + sequencer**
  (one `tick()` = one T-state, bus activity identical to the real chip's),
- a **two-pass assembler** for classic Intel/CP/M syntax,
- a **disk and a file system** (8080FS) implemented *twice* — once in assembly inside the OS,
  once in Python as a PC tool — and tested to stay byte-for-byte identical,
- **a small operating system written in 8080 assembly**: boot ROM, shell, interrupts,
  80×25 text screen, mouse, file manager, program loader and a full-screen text editor,
- a **tkinter GUI** to watch it all run: registers, memory, control signals, and the screen,
- a **[browser demo](https://alimed123.github.io/i8080-computer/)** that runs the same Python code
  under Pyodide, with a **debugger**: registers and flags, disassembly, memory, breakpoints, step, step over, step out and run to cursor,
  editable registers and memory,
- and **3,400+ tests**, including the historic 8080 diagnostics (TST8080, 8080PRE, CPUTEST).

It started as the *reference model* for a later VHDL/FPGA build of the same machine, so the
Python is deliberately written like hardware: combinational parts are pure functions, state
changes only inside a T-state, and there is no "run a whole instruction at once" shortcut.

<p align="center">
  <img src="docs/images/demo.gif" alt="The 8080 OS booting in the emulator: DIR, HI, SUM, HELP and the FILES icon view" width="760">
</p>

<sub>Real output from the emulator, rendered headlessly by [`tools/render_screen.py`](tools/render_screen.py) —
boot, `DIR`, `HI` (a program loaded from the emulated disk), `SUM 100`, `HELP`, and `FILES`.
Individual frames are in [`docs/images/`](docs/images).</sub>

## Architecture

```mermaid
flowchart TB
    subgraph tools["Tools on the PC"]
        ASM["asm8080<br/>two-pass assembler"]
        FST["fs8080<br/>disk-image tool"]
        DEMO["cpu8080.demo<br/>T-state trace"]
        CPM["cpu8080.cpm<br/>fake CP/M harness"]
    end

    subgraph frontends["Front ends"]
        GUI["gui8080<br/>tkinter: registers, memory,<br/>signals, screen, mouse"]
        TERM["cpu8080.computer<br/>terminal console"]
    end

    subgraph os["os8080 — the OS, in 8080 assembly (ROM)"]
        SH["shell"]
        FM["FILES<br/>icon file manager"]
        PL["program loader<br/>(.COM at 2100H)"]
        SYS["system-call table at 0040H<br/>PUTCHAR GETCHAR FLOAD FSAVE …"]
        FSA["8080FS driver"]
        DRV["console · screen · mouse<br/>disk · interrupt drivers"]
        SH --> SYS
        FM --> SYS
        PL --> SYS
        SYS --> FSA --> DRV
        SYS --> DRV
    end

    subgraph hw["Simulated hardware (cpu8080/)"]
        subgraph cpu["CPU"]
            CU["control unit<br/>IR + M-cycle + T-state + flags<br/>→ microcode table → control signals"]
            DP["datapath<br/>register file · ALU · ACT/TMP · F<br/>address latch · data buffer"]
            CU -- "control signals" --> DP
        end
        BUS["system bus<br/>MEMR · MEMW · IOR · IOW · INTA"]
        MEM["ROM 8 KB · RAM 56 KB<br/>video memory at E000H"]
        IO["I/O ports: console · keyboard ·<br/>screen/cursor · mouse · timer ·<br/>interrupt controller · disk"]
        DP <--> BUS
        BUS <--> MEM
        BUS <--> IO
    end

    ASM -- "ROM / .COM images" --> MEM
    FST -- "disk.img" --> IO
    DRV -- "IN / OUT" --> IO
    CPM --> BUS
    DEMO --> CPU
    GUI --> BUS
    TERM --> BUS
    os -. "runs on" .-> cpu
```

## Features

**CPU** (`cpu8080/`)
- All 244 documented 8080 opcodes plus the 12 undocumented aliases.
- Microcode in Intel's own notation (`PC->ADDR`, `DATA->IR`, `(ACT)+(TMP)->A` …); every opcode
  is checked against the datasheet's byte count and T-state count by an independent table.
- The 8080's quirks are modelled on purpose (`AC` after `SUB`/`CMP`, `ANA`'s `AC`, `DAA` after
  addition only, conditional `CALL` 11/17 T-states, conditional `RET` 5/11, …).
- Real interrupt behaviour: INTR sampled every instruction, `INTA` cycle, `EI` delayed by one
  instruction, `RST n` supplied by an interrupt controller.
- Microcode is compiled once into flat per-T-state closures, so it runs at roughly
  **2 million T-states per second** (about a real 2 MHz 8080) in plain Python.
- `explain()` / `cpu8080.demo` can narrate what every T-state does.
- `cpu8080.disasm`: listings with labels and jump targets, and the code *around* an address
  (it works out where the instructions before PC start).
- `Computer.run()` can stop at breakpoints or after N instructions, for debuggers.

**System**
- 64 KB address space: 8 KB ROM, RAM, 80×25 text video memory with inverse video and a
  graphics character set (boxes, icons, shades).
- Timer (100 Hz in the OS, counted in CPU T-states so runs are reproducible), keyboard with
  arrow/Home/End/PgUp/PgDn/Delete codes, mouse with a hardware-drawn pointer, and a
  sector-based disk behind ports `10H–15H`.

**OS** (`os8080/`, ~3,700 lines of 8080 assembly, including the editor)
- Shell with `HELP MEM SET GO SUM UPTIME CLS DIR TYPE LOAD SAVE DEL FORMAT FILES RUN EDIT`.
- `.COM` program loader, file calls for programs (`FLOAD FSAVE FDEL FDIR ERRMSG`), and
  a documented, append-only system-call table at `0040H`.
- `FILES` icon view you can drive with the mouse or arrow keys.
- `EDIT.COM`: a full-screen gap-buffer text editor (insert, delete, navigate, click to place the
  cursor, Ctrl+S save, unsaved-changes prompt) written in 8080 assembly.
- Demo programs on the starter disk: `HI`, `ECHO`, `CLOCK` (interrupt-driven), `PRIMES n`
  (a sieve of Eratosthenes up to 30000) and `LIFE` (Conway's Game of Life on the whole screen,
  with each grid row a 256-byte page so the neighbours are `INR`/`DCR H` and `L` away), and
  `GUESS` (a number guessing game with line editing, in about 170 lines; it picks its number from the
  clock's hundredths of a second).

**Browser demo** (`web/`, `web8080/`)
- The real Python emulator in a Web Worker, drawn on a canvas with the OS's character set; box-drawing
  and block characters are drawn as pixel-snapped rectangles, so frames join up without gaps.
- A **debugger** driven by the Python CPU: live registers and flags, the stack, disassembly around PC
  with the ROM's labels, a scrollable 64 KB hex view, breakpoints by address or label, Run/Pause, Step,
  Step over, Step out, run to cursor, click-to-edit registers, flags and memory, and the labels of
  the program you loaded from the disk (see [The debugger](#the-debugger)).
- One-click buttons to run `LIFE`, `PRIMES`, `FILES` and friends; works on narrow screens too.

**Tooling**
- `asm8080`: labels, `ORG EQU SET DB DW DS INCLUDE END`, expressions with
  `+ - * / MOD SHL SHR AND OR XOR NOT HIGH LOW $`, listings. It reassembles the 1980
  `TST8080.ASM` into exactly the official `TST8080.COM`.
- `fs8080`: create, list, put, get, delete and format disk images from the PC.
- A headless screen renderer (`tools/render_screen.py`) used for the images above.

## ISA and microcode in one minute

The programmer's view is the classic 8080: `A`, `B C D E H L` (pairs `BC DE HL`, with `M` =
the byte at `HL`), `SP`, `PC`, and flags `S Z 0 AC 0 P 1 CY`. An instruction is 1–5 machine
cycles of 3–5 T-states each, so 4–18 T-states; `M1` is always the opcode fetch.

Each opcode is a list of machine cycles; each machine cycle is a list of T-states; each T-state is
a list of micro-operations. For example, `CALL a16` (17 T-states) from `cpu8080/microcode.py`:

```
M1 fetch        PC->ADDR | PC+1->PC | DATA->IR | SP-1->SP | -
M2 mem read     PC->ADDR | PC+1->PC | DATA->Z
M3 mem read     PC->ADDR | PC+1->PC | DATA->W
M4 stack write  SP->ADDR | SP-1->SP | PCH->DATA
M5 stack write  SP->ADDR | -        | PCL->DATA, WZ->PC
```

You can watch any program execute this way:

```console
$ python -m cpu8080.demo --brief
addr  bytes     instruction    what it does                      result
0000  31 00 00  LXI SP,0000H   SP = 0000H                        SP=0000
0003  21 00 20  LXI H,2000H    HL = 2000H                        HL=2000
0006  36 03     MVI M,03H      memory[HL] = 03H                  [2000]=03
0008  3E 05     MVI A,05H      A = 05H                           A=05
000A  86        ADD M          A = A + memory[HL]                A=08  flags=.....
000B  CD 10 00  CALL 0010H     call subroutine at 0010H          SP=FFFE  [FFFF]=00  [FFFE]=0E  jumped to 0010
0010  47        MOV B,A        B = A                             B=08
0011  C9        RET            return from subroutine            SP=0000  jumped to 000E
000E  76        HLT            stop the CPU                      CPU halted

Halted after 83 T-states.
```

Drop `--brief` to see every T-state (`M1 T1 fetch 0000 PC->ADDR`, …) with the address bus, strobes
and data bus. The full design — memory map, I/O ports, microcode format, interrupt timing, the
two places where the model intentionally differs from the silicon, and how each Python module maps
to a VHDL entity — is in [`docs/design.md`](docs/design.md).

### Memory map

```
0000H-1FFFH   ROM 8 KB    the OS (reset vector, RST 1/2/3 interrupts, system-call table at 0040H)
2000H-20FFH   RAM         OS variables
2100H-DFFFH   RAM         free; RUN loads .COM programs at 2100H
E000H-E7CFH   RAM         video memory, 80 x 25 characters (bit 7 = inverse)
F800H-FCFFH   RAM         directory + sector buffer
FD00H-FFFFH   RAM         stack
```

## Quickstart

Requires **Python 3.12+**. There are **no runtime dependencies** (the GUI uses `tkinter`, which
ships with Python — on some Linux distros install `python3-tk`).

```bash
git clone https://github.com/alimed123/i8080-computer.git
cd i8080-computer
python -m pip install -e ".[dev]"     # optional: only needed for pytest and `pip install`
```

Everything is also runnable straight from the clone with `python -m …`:

```bash
# 1. Run the tests
python -m pytest

# 2. Assemble a program (writes examples/hello.bin; -l prints the listing)
python -m asm8080 examples/hello.asm -l

# 3. Run an assembly program as a ROM in your terminal (prints a greeting, slowly)
python -m cpu8080.computer examples/hello.asm

# 4. Watch a program execute instruction by instruction (or T-state by T-state)
python -m cpu8080.demo --brief
python -m cpu8080.demo --asm examples/hello.asm --brief

# 5. Boot the OS in your terminal (Ctrl+C stops; a disk.img with starter files is made on first run)
python -m cpu8080.computer os8080/boot.asm

# 6. Boot the OS in the GUI (registers, memory, signals, console + the "8080 screen" window with mouse)
python -m gui8080
python -m gui8080 examples/hello.asm       # any .asm or .bin ROM
python -m gui8080 --no-disk                # no disk at all

# 7. Work with disk images from the PC
python -m fs8080 disk.img new               # new formatted 256 KB disk
python -m fs8080 disk.img starter           # put HI, ECHO, CLOCK, EDIT and README on it
python -m fs8080 disk.img dir
python -m fs8080 disk.img put notes.txt
python -m fs8080 disk.img get HI.ASM
```

In the OS, try `HELP`, `FILES`, `EDIT NOTES.TXT`, `HI`, `ECHO HELLO THERE`, `CLOCK`, `UPTIME`,
`SUM 100`, `TYPE HI.ASM`. In the GUI, `F5` runs/pauses and you can single-step by T-state or by
instruction. To regenerate the screenshots: `pip install -e ".[docs]" && python tools/render_screen.py`.

### Write your own program for the OS

Programs are `.COM` files loaded at `2100H` that `RET` to the shell. They call the OS through the
fixed system-call table (`PUTS` is at `0043H`, `GETCHAR` at `004CH`, …). The shipped
`os8080/files/HI.ASM` is the smallest example (`PRIMES.ASM` and `LIFE.ASM` are bigger ones):

```asm
SYS_PUTS EQU    0043H           ; print the text at HL, up to a 0 byte

        ORG     2100H           ; RUN loads programs here
        LXI     H,TEXT
        CALL    SYS_PUTS
        RET                     ; back to the shell

TEXT:   DB      'Hi! I was loaded from the disk.',0
```

Assemble it, put it on a disk with `fs8080 … put`, boot the OS, and type its name.

## Run it in the browser

**Live:** <https://alimed123.github.io/i8080-computer/>

<p align="center">
  <img src="docs/images/web-demo.png" alt="The browser demo: LIFE, the Game of Life in 8080 assembly, running on the emulated screen" width="760">
</p>

The web demo does not port the emulator to JavaScript. It runs **the same Python packages**
(`cpu8080`, `asm8080`, `fs8080`) in the browser with [Pyodide](https://pyodide.org)
(CPython compiled to WebAssembly):

- **Build** (`python web/build.py`, run by [`pages.yml`](.github/workflows/pages.yml) on every push):
  assembles the OS ROM from `os8080/boot.asm`, makes a **fresh starter disk** with `fs8080.starter`,
  zips the Python packages, and reads the shell's `HELP` text from `shell.asm` for the help panel.
- **Run:** a module **Web Worker** (`web/worker.js`) loads Pyodide and
  [`web8080`](web8080/machine.py), a thin layer over `Computer`. Each step of its loop runs a
  time-boxed slice of T-states sized to the chosen clock (2 MHz by default) and posts video
  memory, the cursor and the mouse pointer, so the page never freezes. Time the CPU spends in `HLT`
  waiting for an interrupt passes at once, just as on the PC.
- **Draw and input:** the page (`web/app.js`) draws the 80×25 screen on a `<canvas>` with the
  OS's own character set, including inverse video and the hardware mouse pointer. Lines, corners and
  blocks (`─ │ ┌ ═ ║ ╔ █ ▀ ▄ ░`…) are drawn as rectangles snapped to device pixels rather than font
  glyphs, the way a text-mode font ROM fills the whole cell, so the OS's frames have no gaps.
  Keys, including arrows, Ctrl+S and Esc, and the mouse go to the emulated keyboard and mouse ports.
- **Tests:** `tests/test_web8080.py` and `tests/test_debugger.py` check the glue under pytest.
  `web/e2e.py` serves the built site and drives it in headless Chromium. It waits for the prompt,
  then runs `DIR` and `SUM`, saves a file in `EDIT`, clicks an icon in `FILES`, checks the canvas
  pixels where box-drawing lines cross from one row to the next, drives the debugger (pause, step,
  a breakpoint at `PUTCHAR`, step over a `CALL`, run to a line, the context menu, step out, editing
  registers, flags and memory, the memory view) and runs `PRIMES` (stopping inside it at its own
  label `NEXTP`) and `LIFE`.
  The deploy only goes out if that passes.

```bash
pip install -e ".[dev,web]" && python -m playwright install chromium
python web/build.py --out _site                # then serve it: python -m http.server -d _site
python web/e2e.py _site                        # the browser test
```

The first visit downloads about 12–13 MB (Pyodide and the Python standard library, from the
jsDelivr CDN), and later visits are cached. It needs a current browser with WebAssembly and
module workers, such as recent Chrome, Edge, Firefox or Safari (CI tests it in headless Chromium).
On phones, use the command box or the Run buttons under the screen.

### The debugger

<p align="center">
  <img src="docs/images/debugger.gif" alt="A recording of the debugger: pause and step, a breakpoint at PUTCHAR stops the CPU when a key is typed, step over and step out, then LIFE runs and is paused inside its own code, with its labels" width="900">
</p>

<p align="center">
  <img src="docs/images/web-debugger.png" alt="The debugger panel, paused just after a breakpoint at PUTCHAR while PRIMES prints: registers, flags, stack, disassembly with the OS's labels, and the hex view of video memory" width="760">
</p>

Under the screen (it folds away) is a debugger for the running machine. It is not a JavaScript
model of the CPU: the page sends commands to the worker, and the worker asks
[`web8080.WebMachine`](web8080/machine.py), i.e. the same Python CPU, to step, run or stop, and to
describe itself with `WebMachine.debug()`.

| | |
|---|---|
| **Registers** | `A B C D E H L SP PC`, highlighted when they change; the flags `S Z AC P CY` as lit badges; the top six words of the stack. |
| **Code** | the instructions around PC, from [`cpu8080.disasm`](cpu8080/disasm.py), with the OS ROM's labels (`CALL PUTCHAR`, not `CALL 1418H`; `web/build.py` writes them to `labels.json`). Click a line to set or clear a breakpoint. |
| **Memory** | all 64 KB, 16 bytes a row with ASCII, scrolled like a page (only the rows in sight are drawn and fetched). PC, SP and breakpoints are marked. Jump to PC, SP, HL, the screen (`E000H`), the program area (`2100H`) or any address or label. |
| **Run / Pause** (<kbd>F8</kbd>) | pauses the CPU between two instructions; the top toolbar's Pause is the same button. |
| **Step** (<kbd>F11</kbd>) | runs one instruction. In `HLT` it waits for the next interrupt and stops at the first instruction of its handler. |
| **Step over** (<kbd>F10</kbd>) | on a `CALL`, `Ccc` or `RST`, runs until it returns: PC back at the next instruction *and* SP at the same depth, so recursive calls work. Anything else is a plain step. |
| **Step out** (<kbd>Shift</kbd>+<kbd>F11</kbd>) | runs until the routine you are in returns: stops after the `RET` that takes SP above where it is now, so calls made on the way are run through, and it works inside recursion. |
| **Run to cursor** | <kbd>Alt</kbd>-click a code line (or right-click it, then *Run to here*): runs until PC gets there; breakpoints on the way still stop it. The same menu has *Toggle breakpoint* and *Show in memory*. |
| **Editing** | click a register to type a new value in hex (<kbd>Enter</kbd> saves, <kbd>Esc</kbd> cancels), click a flag to flip it, click a byte in the memory view to change it. The value is checked by [`parse_hex`](web8080/machine.py) in Python and goes to the real CPU through the worker; a bad value or a write to the ROM (which ignores writes, as on the real machine) shows a message and nothing changes. |
| **Breakpoints** | type an address (`0043`, `43H`, `0x43`) or a label (`PUTS`) and press Add, or click a code line; remove them from their chips. The CPU stops *before* the instruction at a breakpoint runs. |
| **Reset** | the reset button: PC goes back to `0000H`, memory and disk are kept. |

**Programs from the disk have labels too.** `python -m asm8080 PRIMES.ASM -s PRIMES.SYM` writes a
symbols file (one `ADDRESS NAME` line per label), and `fs8080.starter.starter_symbols()` has the
labels of every program on the starter disk. `web/build.py` writes them to `programs.json`; when one
of those programs is in memory at `2100H` (recognised by its first bytes, so it still works while
its data changes) the debugger shows its labels beside the ROM's, accepts them in breakpoints
(`NEXTP`) and names the program next to PC. Data addresses are named as well, `LHLD SQUARE`.

Try it: add a breakpoint at `PUTCHAR`, press a key on the screen, and the CPU stops in the
OS's character output routine; step through it, or step over `CALL SCRPUT`. Or break at `2100H`
and type `PRIMES` to stop at the first instruction of a program loaded from the disk.

Under the hood, `Computer.run()` takes a set of breakpoint addresses and checks PC only at the end
of an instruction (and only when there are breakpoints), so the normal run loop stays as fast as before.

## Project layout

```
cpu8080/      the machine: alu, regfile, signals, microcode, control, datapath, cpu, bus,
              interrupts, screen/mouse, disk, keys, computer (the whole system), cpm, explain, demo,
              opcodes and disasm (the disassembler)
asm8080/      the assembler (assembler.py, expressions.py) and its command line
fs8080/       8080FS file system (Python implementation), starter disk, disk-image tool
gui8080/      tkinter front end: app, screen window, and session (the testable window logic)
os8080/       the OS in 8080 assembly: boot.asm includes shell, filecmds, fm, filecalls, fs, disk,
              screen, mouse, console, interrupts, … ; files/ holds the starter-disk programs
examples/     hello.asm — a small program to experiment with
web8080/      glue for the browser demo and its debugger (runs under Pyodide; tested with pytest)
web/          the browser demo: page, worker, build script (build.py) and browser test (e2e.py)
tools/        render_screen.py (headless screen renderer), record_debugger.py (the debugger GIF)
docs/         design.md (the full design document) and images/
tests/        pytest suite; tests/roms/ holds third-party 8080 diagnostics (see below)
```

## Testing

```bash
python -m pytest                                  # ~3,400 tests, about half a minute
CPU8080_SLOW_TESTS=1 python -m pytest tests/test_diagnostics.py   # + CPUTEST (minutes)
```

The suite goes from the bottom of the stack to the top:

- **ALU, registers, microcode:** every flag case and 8080 quirk; every opcode's byte count and
  T-state count against the datasheet table.
- **CPU and interrupts:** every instruction group, bus cycles T-state by T-state, `EI`/`HLT` races,
  and a check that fast-forwarding through `HLT` waits takes every interrupt in the exact same T-state.
- **Assembler:** round-trips every instruction through the disassembler, and reassembles the 1980
  `TST8080.ASM` into exactly the official `TST8080.COM`.
- **OS:** boots the real ROM and drives it by typing at the shell, clicking `FILES`, running
  `EDIT.COM`, and checking what is saved on the disk. `PRIMES` is checked against Python, `GUESS` is played (including binary search to win in 7), and `LIFE`
  against Conway's rules, generation by generation, read off video memory.
- **Debugger:** breakpoints, step, step over and step out (including recursion), run to cursor, edits
  and their validation, the disassembler's view of the code before PC, labels (the ROM's and the
  disk programs'), symbol files, and the memory window.
- **File system:** the 8080's assembly implementation and the Python implementation perform the same
  random saves and deletes and must leave **byte-identical disks after every step**.
- **GUI:** the window logic is plain Python (`gui8080/session.py`); the tkinter layer has a smoke test
  that is skipped when no display is available. The screen window and `tools/render_screen.py` draw
  box-drawing characters as pixel-exact rectangles ([`cpu8080/boxdraw.py`](cpu8080/boxdraw.py)); the tests
  check at several cell sizes that lines meet exactly between rows.

### The historic CPU diagnostics

`tests/roms/` contains four well-known public 8080 test programs, run under a tiny fake CP/M
(`cpu8080/cpm.py`: a few bytes of real 8080 code that handle "print character" and "print string"):

| Program | What it checks | Status |
|---|---|---|
| `8080PRE` | preliminary sanity test | passes (normal test run) |
| `TST8080` | Microcosm Associates 1980 CPU diagnostic | passes (normal test run) |
| `CPUTEST` | SuperSoft *Diagnostic II*, includes a timing test | passes: `CPU TESTS OK`, 33,972,221 instructions, ~1.5 min (`CPU8080_SLOW_TESTS=1`) |
| `8080EXM` | full instruction exerciser, CRC-checked against real silicon | included; needs ~24 billion T-states (~3 h), so it is not part of the automated runs |

```console
$ python -m cpu8080.cpm tests/roms/TST8080.COM
MICROCOSM ASSOCIATES 8080/8085 CPU DIAGNOSTIC
 VERSION 1.0  (C) 1980

 CPU IS OPERATIONAL
```

These ROMs belong to their original authors; see [Credits and licenses](#credits-and-licenses).

## Roadmap

- [ ] **VHDL port to an FPGA.** The Python model is the reference: for the same program the
  hardware must produce the same bus activity, T-state by T-state. VGA text output and a PS/2
  keyboard/mouse reproduce the screen and keyboard ports; an SD card sits behind the disk ports.
- [ ] Run the full **8080EXM** exerciser to completion (needs a faster, separately verified model;
  the clock-level core stays the reference).
- [ ] Extend the CPU to a **Z80** (a superset of the 8080).
- [ ] More OS: a CP/M-style BDOS layer, more utilities, a proper assembler/linker in the OS itself.
- [x] Microcoded CPU, 256 opcodes, interrupts, assembler, disk and file system, shell, loader,
  screen and mouse, file manager, text editor, GUI, official diagnostics (8080PRE, TST8080, CPUTEST),
  browser demo with a debugger.

## Credits and licenses

Original code is released under the [MIT License](LICENSE) © 2026 Mohamed Ali Saboundji.

The 8080 diagnostic programs in `tests/roms/` are third-party works by Microcosm Associates
(Kelly Smith; updated by Mike Douglas), Ian Bartholomew and Frank Cringle, and SuperSoft Associates.
They are included unmodified for testing, taken from
[superzazu/8080](https://github.com/superzazu/8080/tree/master/cpu_tests), and are **not** covered
by the MIT license. See [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) for details.

Design references: Intel *8080 Microcomputer Systems User's Manual* (1975), Intel *8080/8085 Assembly
Language Programming Manual*, Ken Shirriff's 8080 die articles at [righto.com](https://www.righto.com),
and the T80 VHDL core. "Intel" and "8080" are trademarks of Intel Corporation; this project is not
affiliated with Intel.
