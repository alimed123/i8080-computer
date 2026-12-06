# 8080 CPU + OS — Design

Status: agreed 2026-10-12. Update this file whenever a decision changes.

## Goal

Build an Intel 8080 in Python that is accurate to the clock cycle. Add a small OS that boots
from ROM and a simple tkinter GUI to watch it run.

Later, the same design is rebuilt in VHDL on an FPGA. So the Python code is the **reference
model**. For the same program, the VHDL version must produce the same bus activity, T-state
by T-state.

## Decisions

| Topic | Decision | Reason |
|---|---|---|
| CPU | Intel 8080: all 244 documented opcodes, plus the 12 undocumented aliases | Real, well-documented chip with existing test programs. The Z80 is a superset, so we can extend later. |
| Address bus | 16-bit (64 KB) | Room for an OS and programs |
| Simulation level | Clock level: one `tick()` = one T-state | Same structure as the future FPGA control unit |
| Control unit | Microcode table + sequencer | Easier to read, test and port than the real chip's random logic. Same behaviour at the pins. |
| External bus | Simplified system bus: `MEMR`, `MEMW`, `IOR`, `IOW`, `INTA` | This is what the 8228 system controller produces from the 8080 status byte, and what an FPGA design uses |
| Assembler | Our own (`asm8080/`), classic Intel / CP/M syntax (`MOV`, `MVI`, `LXI` ...) | Shares the opcode table. Checked by assembling TST8080.ASM (1980) into exactly the official TST8080.COM. |
| GUI | tkinter | Comes with Python |
| HDL | VHDL (later) | Already known. The T80 core (VHDL, has an 8080 mode) is a reference. |
| Python | 3.12+, no runtime dependencies; pytest for tests | |

## The CPU (programmer's view)

Registers:

- `A` accumulator; `B C D E H L`, usable as pairs `BC DE HL`; `SP`, `PC` (16-bit); `F` flags.
- `M` is not a register. It means "the memory byte at the address in HL".
- Internal, not visible to programs: `IR` (instruction register), `W Z` (temporary pair for
  addresses read from memory), `TMP`, `ACT` (ALU input latches), `INTE` (interrupt enable).

Flags `F` (bit 7 to bit 0): `S Z 0 AC 0 P 1 CY`. Bits 5 and 3 always read 0, bit 1 always reads 1.

Reset: `PC = 0000H`, `INTE = 0`. On the real chip all other registers are undefined after
reset. We set them to 0, but programs must not rely on that.

Timing: an instruction is 1 to 5 machine cycles (M1 to M5). Each machine cycle is 3 to 5
T-states, so an instruction takes 4 to 18 T-states. M1 is always the opcode fetch.

8080 quirks we model on purpose (the Z80 and 8085 behave differently):

- After `SUB SBB CMP SUI SBI CPI DCR`, `AC` means *no* borrow out of bit 3.
- `ANA`/`ANI` set `AC` to the OR of bit 3 of both operands.
- `DAA` is only correct after an addition.
- Conditional `CALL` takes 11 T-states (not taken) or 17 (taken). Conditional `RET` takes 5 or 11.
  Conditional `JMP` always takes 10.

## The system

Memory map:

```
0000H - 1FFFH   ROM   8 KB   boot code / OS (the 8080 starts at 0000H), os8080/*.asm
    0000H         JMP BOOT
    0008H         RST 1: the timer interrupt (JMP TIMER_INT)
    0010H         RST 2: the keyboard interrupt (JMP KEY_INT)
    0018H         RST 3: the mouse interrupt (JMP MOUSE_INT)
    0020H-003FH   free (RST 4-7)
    0040H         system call table (fixed addresses, like the CP/M BIOS):
                    0040H PUTCHAR  0043H PUTS  0046H PUTDEC  0049H NEWLINE
                    004CH GETCHAR  004FH PUTHEX  0052H KEYHIT  0055H UPTIME
                    0058H MOUSE    005BH CLICK 005EH CLS     0061H GOTOXY
                    0064H FLOAD    0067H FSAVE 006AH FDEL    006DH FDIR
                    0070H ERRMSG
                  System calls keep BC, DE and HL (except results in HL); they may
                  change A and the flags.
                  New entries are only ever added at the end.
2000H - 20FFH   RAM          used by the OS (the command line, file variables)
2100H - DFFFH   RAM          free for programs; RUN loads a .COM program at 2100H
E000H - E7CFH   RAM          video memory: 80 x 25 characters, row by row (bit 7 = inverse)
F800H - FCFFH   RAM          used by the OS (the directory, a sector buffer)
FD00H - FFFFH   RAM          the stack
```

I/O ports (a separate 256-port space, reached with `IN` / `OUT`):

```
00H  console status   IN: bit 0 = a key is waiting
01H  console data     OUT: print a character   IN: read a key (see "The keyboard")
08H  interrupt mask   OUT/IN: which sources may interrupt (bit 0 timer, 1 keyboard, 2 mouse)
09H  interrupts       IN: which sources want attention; OUT: a 1 bit clears that request
0AH  timer period     OUT/IN: milliseconds between timer ticks (0 = off)
10H  disk sector low  OUT (selecting a sector also starts the buffer at byte 0)
11H  disk sector high OUT
12H  disk command     OUT: 01H read sector into buffer, 02H write buffer to sector
     disk status      IN: bit 0 = error, bit 7 = busy; FFH = no disk at all
13H  disk data        IN/OUT: the 256-byte buffer, one byte at a time
14H  disk size low    IN: sectors on the disk
15H  disk size high   IN
20H  cursor column    OUT/IN: where the screen shows the text cursor (FFH hides it)
21H  cursor row       OUT/IN
24H  mouse column     IN (0-79)
25H  mouse row        IN (0-24)
26H  mouse buttons    IN: held now (bit 0 left, bit 1 right)
27H  mouse pointer    OUT/IN: bit 0 = show the pointer
28H  mouse presses    IN: buttons pressed since this port was last read (reading clears it)
```

### The screen and the mouse

The screen shows video memory (E000H-E7CFH): 80 x 25 characters, one byte each, bit 7 =
inverse video. The CPU just writes memory, and the screen hardware reads it, as a VGA text
controller with a font ROM would on the FPGA. The GUI shows it in its "8080 screen" window.

The character set (the font ROM): 20H-7EH are ASCII; 00H-1FH and 7FH are graphics for
boxes and icons (`GRAPHICS` in `cpu8080/screen.py`):

```
00-07   (space) ┌ ┐ └ ┘ ─ │ ├        10-17   ║ ╔ ╗ ╚ ╝ █ ▀ ▄
08-0F   ◄ ┤ ♪ ┬ ┴ ☺ ┼ ═              18-1F   ░ ▒ ▓ ■ ● ► ▲ ▼        7F  ⌂
```

PUTCHAR uses BS, LF and CR (08H, 0AH, 0DH) itself, so those three pictures only show when
a program writes them into video memory.

The mouse reports which character cell it is over, and its buttons. The screen hardware
draws the pointer itself (it inverts the cell under it), so the CPU never redraws anything
when the mouse moves. A press or release asks for an interrupt (RST 3). Presses are latched
(port 28H) so a click that is over before the CPU looks is not lost.

In the OS, PUTCHAR prints on the screen (and still on the console): CR, LF with scrolling,
BS, and characters with bit 7 in inverse video. The mouse interrupt keeps the last left
click for the CLICK system call.

FILES shows the files as icons, 6 to a row (up to 24): a program (.COM) is a double box
with a "play" sign, anything else a page. Click one, or choose one with the arrow keys and
press Enter: a program runs; any other file opens in EDIT (or, if EDIT.COM is not on the
disk, is shown as TYPE shows it). [ Exit ] or Esc goes back to the shell. After a program,
FILES comes straight back if the program left the screen empty (as EDIT does); otherwise
it waits for a key or a click, so what the program printed can be read.

### The keyboard

A key that types a character sends its ASCII code (Enter sends CR, Backspace BS). The keys
that type nothing send codes from 80H up, which no character uses (`cpu8080/keys.py`):

```
80H Up   81H Down   82H Left   83H Right   84H Home   85H End
86H Page Up   87H Page Down   88H Delete (the character at the cursor)
```

On the FPGA, the keyboard controller turns the PS/2 keyboard's scan codes into these same
codes. On the PC, the GUI translates Tk's key names, and the terminal translates a Windows
console's two-code keys and VT100/xterm escape sequences.

### Programs and the file calls

A program is a .COM file, loaded at 2100H and called with DE pointing to its arguments; it
returns with RET. It uses the system calls (the table at 0040H). The file calls name a file
by text, as it would be typed (NAME or NAME.EXT and a 0, upper or lower case):

```
FLOAD   HL = name, DE = where, BC = most bytes   load the file; NC: HL = its length
FSAVE   HL = name, DE = data,  BC = length       save it (replacing a file of that name)
FDEL    HL = name                                delete it
FDIR    A = 0 to start, then the A it returned   the next file: its name (text) to DE,
                                                 HL = its length; CY, A = 0: no more
ERRMSG  A = an error number                      HL = its message
```

They print nothing. On a failure they return CY with an error number in A:

```
1 disk error (or no disk)    4 bad file name       7 does not fit in the memory given
2 disk not formatted         5 the disk is full    8 RUN: not a .COM file
3 no such file               6 directory full      9 RUN: program too big
```

The shell's own commands use the same routines, and print the same messages (`errors.asm`).

### EDIT

EDIT.COM (`os8080/files/EDIT.ASM`) is a full-screen text editor, and the first program
built on the file calls: `EDIT NAME.TXT`, or open a file from FILES. Typing inserts;
Backspace and Delete delete; the arrows, Home, End, Page Up and Page Down move; a click
puts the cursor there; Ctrl+S saves; Esc leaves (asking first if there are unsaved changes).

The text is in one block of memory (3000H up to video memory, 45 KB) with a gap at the
cursor, a "gap buffer": typing puts characters into the gap, and moving the cursor moves
characters across it, so no keystroke has to move the whole text. In memory a line ends
with just LF; a file that had CR LF line ends (or a new one, as CP/M text files have them)
gets its CRs back when it is saved, and a file with LF line ends keeps them. EDIT writes
video memory directly and only draws the rows that changed: a typed letter costs about
12 ms of the 8080's time, a full screen about 140 ms.

### Interrupts

As in the 8080 datasheet. The CPU samples its INTR input (`bus.interrupt_requested()`) at the
end of every instruction, and in every T-state while halted. If INTE is set, it accepts:
INTE is cleared, the CPU leaves the halt state, and the next instruction starts with an
**INTA** machine cycle instead of a fetch. PC goes out on the address bus but is not
incremented, and the opcode is read from the interrupting device: the interrupt controller
(`cpu8080/interrupts.py`) supplies `RST 1` for the timer or `RST 2` for the keyboard (the
timer first). The rest is the normal RST microcode: push PC, jump to 8 * n. 11 T-states.

`EI` takes effect only after the instruction that follows it, so an interrupt can never
come between `EI` and the next instruction. That makes `EI` / `HLT` safe (the OS's GETCHAR
relies on it), and lets a handler end with `EI` / `RET`.

The timer counts the CPU's T-states (2,000 per millisecond), not the PC's clock, so the
same program always sees the same timing. When the CPU waits in HLT, `Computer.run` jumps
straight to the T-state before the next timer tick instead of ticking through the wait;
a test checks that every interrupt is still taken in exactly the same T-state.

The OS keeps a 100 Hz clock (UPTIME), and takes keys into a 16-key buffer in the keyboard
interrupt. When the buffer is full it stops listening to the keyboard (the keys wait in the
keyboard) until GETCHAR has made room, so no key is ever lost. GETCHAR waits in HLT.

### The disk and the file system (8080FS)

The disk is an image file on the PC (`disk.img`, made with a few files on first use), in
256-byte sectors. A file-backed disk reads and writes the file directly. On the FPGA it can
be an SD card behind the same ports.

```
sector 0      header: "8080FS", version 1, size in sectors
sectors 1-4   directory: 64 entries x 16 bytes
                name 8, type 3, flags 1 (01H = in use), first sector 2, length 2
sector 5...   file data; each file is one continuous run of sectors
```

A new file goes in the first free directory entry and the first gap of free sectors big
enough for it ("first fit"). There are two versions that must agree exactly: the OS's,
in assembly (`os8080/fs.asm`), and a Python one (`fs8080/`), which is also the PC tool:
`python -m fs8080 disk.img dir | put | get | del | new | format`. A test runs random saves
and deletes on both and checks the disks stay identical, byte for byte.

### The OS source

`os8080/boot.asm` is the start of the ROM: the reset and interrupt vectors, the system call
table and BOOT. It includes the rest, one part of the OS per file:

```
defs.asm        names for the I/O ports, characters, and the OS's RAM (only EQUs)
shell.asm       the shell, and the commands that need no disk
filecmds.asm    the file commands, and RUN
fm.asm          FILES: the files as icons, to open
filecalls.asm   the file system calls, for programs
fs.asm          the file system
errors.asm      the errors: their numbers and messages
disk.asm        the disk driver
cmdline.asm     reading the command line: words and numbers
console.asm     keys, the clock, printing text and numbers
interrupts.asm  the interrupt routines
screen.asm      the screen driver
mouse.asm       the mouse
```

Each file keeps its own messages at its end. All labels are global (one name space for the
whole ROM), as with any single-file assembler; `python -m asm8080 os8080/boot.asm -l` lists
the whole ROM, each included file in its place.

## Simulation model

```
           +----------------------------------------+
 clock --> | CONTROL UNIT                           |
           | IR + M-cycle + T-state + flags         |
           |   -> microcode table -> control signals|
           +-------------------+--------------------+
                               | e.g. {HL_TO_ADDR, MEMR, LOAD_A}
           +-------------------v--------------------+
           | DATAPATH                               |
           | register file (B C D E H L SP PC W Z)  |
           | ALU + A + TMP/ACT + F                  |
           | address latch, data bus buffer         |
           +-------------------+--------------------+
                 address / data / MEMR MEMW IOR IOW INTA
           +-------------------v--------------------+
           | BUS: ROM, RAM, I/O ports               |
           +----------------------------------------+
```

On every `tick()` (one T-state):

1. The control unit looks at `IR`, the current M-cycle and T-state, and the flags. It outputs
   the set of control signals for this T-state.
2. The datapath applies those signals: loads registers, drives the address bus, runs the ALU.
3. Memory or I/O responds to the bus signals.

How the Python modules map to VHDL:

| Python | VHDL |
|---|---|
| `cpu8080/alu.py` — `alu()` | combinational ALU (one `case` statement) |
| `cpu8080/opcodes.py` | reference data only (used by the assembler, disassembler and tests) |
| `cpu8080/regfile.py` | clocked register file |
| `cpu8080/signals.py` | control signal record / vector |
| `cpu8080/microcode.py` | microcode ROM |
| `cpu8080/control.py` | sequencer state machine |
| `cpu8080/datapath.py` | datapath entity |
| `cpu8080/bus.py` | block RAM / ROM, I/O address decoder |
| `cpu8080/cpu.py` | top-level CPU entity |

### Microcode format

Each opcode's program is a list of machine cycles. Each machine cycle has a bus cycle kind
(fetch, mem read, mem write, stack read/write, io read/write, halt ack, bus idle) and a
list of T-states. Each T-state is a list of micro-operations (`cpu8080/signals.py`):

| Micro-op | Meaning | Intel table notation |
|---|---|---|
| `Addr("HL")` | register pair -> address bus (T1) | `HL OUT STATUS` |
| `Inc("PC")` / `Dec("SP")` | 16-bit increment / decrement | `PC = PC + 1` |
| `Read("Z")` | data bus -> register (T3 of a read cycle) | `B2 -> Z` |
| `Write("TMP")` | register -> data bus (T3 of a write cycle) | `(TMP) -> DATA BUS` |
| `Move("TMP", "C")` | register -> register, or pair -> pair | `(SSS) -> TMP` |
| `Swap("HL", "DE")` | exchange two pairs in one step (XCHG) | |
| `Alu(ADD, "A")` | ALU on A (or L/H for DAD) and TMP; result -> register, flags -> F | `(ACT)+(TMP) -> A` |
| `Cond("NZ")` | test a condition on the flags and latch the result | `JUDGE CONDITION` |
| `IfCond(op)` | run `op` only if the latched condition is true | |
| `Vector()` | RST n: WZ = 8 * n | `(TMP = 00NNN000) -> Z` |
| `SetInte(True)` | set / clear the interrupt enable flip-flop (EI, DI) | `SET INTE F/F` |
| `Halt()` | enter the halt state | `HALT MODE` |
| `IDLE` | the T-state exists, but does nothing | `X` |

A machine cycle can be marked `only_if_cond`. If the latched condition is false, the
instruction ends before that cycle. This is how conditional CALL (11 or 17 T-states) and
conditional RET (5 or 11) get their two timings.

Example: `CALL a16`, 17 T-states (`cpu8080/microcode.py`):

```
M1 fetch        PC->ADDR | PC+1->PC | DATA->IR | SP-1->SP | -
M2 mem read     PC->ADDR | PC+1->PC | DATA->Z
M3 mem read     PC->ADDR | PC+1->PC | DATA->W
M4 stack write  SP->ADDR | SP-1->SP | PCH->DATA
M5 stack write  SP->ADDR | -        | PCL->DATA, WZ->PC
```

Micro-ops in one T-state run in the order listed. A later one may use a value an earlier
one produced (in hardware, a combinational path inside one clock).

### How the simulator runs it fast

The microcode stays the description above. When the program starts, `control.py` lays each
opcode out once as a flat list of steps (one per T-state), and `datapath.compile_op` turns
each micro-op into a small Python function. Running a T-state is then just calling those
functions; nothing is looked up or interpreted while running. `CPU.step()` runs a T-state;
`CPU.tick()` does exactly the same and also returns a `Tick` report (for the GUI and traces).
This runs at about 2 million T-states per second, the speed of a real 2 MHz 8080, and the
behaviour is unchanged: every test, including the official 8080 test programs, still passes.

### Internal timing

The microcode follows Intel's instruction table (*8080 Microcomputer Systems User's
Manual*, Table 2-2), with two exceptions. The real chip uses two tricks that cannot be seen
at the pins. We do not copy them, because they make the internal state confusing to watch
and an FPGA design does not need them:

1. **ALU results are written at once.** On the real chip, `ADD`, `SUB`, the rotates and so on
   do not write A until T2 of the *next* instruction's fetch (Intel's note 9). We write A in
   the instruction's own last T-state. So after "step instruction", A already holds the result.
2. **Jumps load PC directly.** On the real chip, `JMP`, `CALL` and `RET` leave the target in
   WZ. The next fetch puts WZ on the address bus and sets PC = WZ + 1. We copy WZ to PC at
   the end of the instruction, so PC always points to the next instruction.

Bus activity (address, data and strobe in every T-state) and T-state counts are the same
either way.

Rules that keep the Python code portable to hardware:

- Every value is masked to 8 or 16 bits. Python integers never overflow, but hardware does.
- Combinational parts (ALU, decoders) are pure functions with no hidden state.
- Clocked state changes only inside a T-state (`step()` / `tick()`).
- The core has no "run a whole instruction at once" shortcut: every T-state is run, in order.
  If we ever need more speed than that (for example, for the long 8080EXM test), we add a
  separate fast model and check it against this one. This clock-level core stays the reference.

## Verification

1. **Unit tests** for the ALU, covering every flag case, including the quirks above.
2. **Datasheet check.** `opcodes.py` holds the datasheet values (bytes, T-states) and is written
   independently of the microcode. A test runs every opcode and checks that the microcode takes
   exactly that many bytes and T-states.
3. **Real 8080 test programs**: 8080PRE, TST8080, CPUTEST (in `tests/roms`). They are CP/M
   programs, so `cpu8080/cpm.py` provides a tiny fake CP/M: a few bytes of real 8080 code at
   0005H that handle the two calls they use (print a character, print a string), and a HLT at
   0000H for "exit". Run one with `python -m cpu8080.cpm tests/roms/TST8080.COM`.
   8080EXM (the full exerciser) needs about 24 billion T-states. At the current speed (about
   2 million T-states per second) that is about 3 hours, so it is not part of the normal runs.

## Milestones

1. ALU + opcode table, with tests — **done**
2. Register file, control signals, microcode format, sequencer and datapath, proven on a
   first set of instructions — **done**. Try it: `python -m cpu8080.demo`
3. Microcode for all 256 opcodes, each group with tests — **done**. (Interrupts came later,
   with milestone 11.)
4. Pass the 8080 test programs (moved up from last place) — 8080PRE and TST8080 **pass**
   (both in the normal test run); CPUTEST **passes** ("CPU TESTS OK", 33,972,221 instructions,
   255,660,114 T-states, about 3 minutes; run it with `CPU8080_SLOW_TESTS=1`)
5. Assembler — **done**. Two-pass, Intel syntax: labels (colon optional in column 1),
   `ORG EQU SET DB DW DS INCLUDE END`, expressions with `+ - * / MOD SHL SHR AND OR XOR NOT HIGH LOW $`.
   Assembles `tests/roms/TST8080.ASM` to exactly the official binary.
   `python -m asm8080 file.asm -l` (listing), `python -m cpu8080.demo --asm file.asm` (run).
   Example: `examples/hello.asm`
6. Boot ROM: boot, compute something, print it — **done** (`os8080/boot.asm`). Prints a
   banner, adds up 1 to 100, prints 5050, halts. Run it: `python -m cpu8080.computer os8080/boot.asm`
7. GUI: registers, memory, bus/control-signal view, console; step T-state / step instruction / run
   — **done** (`gui8080/`). `python -m gui8080 [rom.asm]`. The window logic is in
   `gui8080/session.py` (no tkinter, fully tested); `gui8080/app.py` only draws it.

The OS, step by step:

8. Shell — **done** (OS v0.2). A `> ` prompt with line editing (Backspace, not case sensitive)
   and the commands HELP, MEM addr, SET addr bytes, GO addr, SUM n. `python -m cpu8080.computer
   os8080/boot.asm` runs it in the terminal (keys go straight to the 8080); the GUI console
   takes keys too.
9. Disk + file system — **done** (OS v0.3). Commands DIR, TYPE name, LOAD name addr,
   SAVE name addr n, DEL name, FORMAT. See "The disk and the file system" above.
10. Program loader — **done** (OS v0.4). `RUN NAME args`, or just `NAME args`, loads
    NAME.COM at 2100H and calls it with DE pointing to the arguments (the rest of the line,
    ending with 0); the program returns with RET. Only .COM files can be run, so a text file
    is never executed by mistake. The shell starts a fresh line before the prompt only if the
    cursor is not already at the start of one (PUTCHAR keeps track of the column).
    The starter disk has HI.COM and ECHO.COM, with their sources (HI.ASM, ECHO.ASM).
11. Interrupts and a timer — **done** (OS v0.5). See "Interrupts" above. New: the UPTIME
    command, the KEYHIT and UPTIME system calls, and CLOCK.COM on the starter disk.
12. Screen and mouse — **done** (OS v0.6). See "The screen and the mouse" above. New: the
    FILES and CLS commands; the MOUSE, CLICK, CLS and GOTOXY system calls.
13. More OS — **done** (OS v0.7). The source is split into files (see "The OS source"
    above), with INCLUDE in the assembler; the split was checked by first cutting the old
    boot.asm into files in its own order, which assemble to the same 4,695 bytes. New: the
    file calls for programs (FLOAD, FSAVE, FDEL, FDIR, ERRMSG), keyboard codes for the keys
    that type nothing, graphics characters, FILES as icons, and EDIT.COM, a text editor.
    `python -m fs8080 disk.img starter` puts the newest starter files on an existing disk.

Then the VHDL port.

## References

- *Intel 8080 Microcomputer Systems User's Manual* (Sept 1975): instruction timing, bus cycles
- *Intel 8080/8085 Assembly Language Programming Manual*: instruction behaviour, flag examples
- Ken Shirriff's articles on the 8080 die (righto.com): ALU and flag internals
- T80 VHDL core (OpenCores): reference for the FPGA stage
