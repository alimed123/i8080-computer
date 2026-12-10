"""The debugger's back end: Computer.run() with breakpoints or an instruction budget, and
WebMachine's step, step over, breakpoints and debug view (what the browser demo shows)."""

import pytest

from asm8080 import assemble
from cpu8080.computer import Computer, rom_from_program
from web8080 import WebMachine
from web8080.machine import rom_and_labels

PROGRAM = """
        ORG     0000H
        LXI     SP,4000H
        MVI     B,3
LOOP:   CALL    TWICE
        DCR     B
        JNZ     LOOP
        HLT
TWICE:  ADD     A               ; A = 2 * A + 1, with a call inside
        CALL    ONE
        RET
ONE:    INR     A
        RET
"""


@pytest.fixture
def program():
    return assemble(PROGRAM)


def machine(program) -> Computer:
    return Computer(rom_from_program(program))


def pc(computer: Computer) -> int:
    return computer.cpu.datapath.regs.read16("PC")


def test_run_stops_at_a_breakpoint_before_the_instruction_runs(program):
    computer = machine(program)
    result = computer.run(breakpoints={program.symbols["ONE"]})
    assert result.breakpoint and not result.halted
    assert pc(computer) == program.symbols["ONE"]
    assert computer.cpu.datapath.read8("A") == 0  # ADD A ran; INR A has not


def test_run_does_not_stop_at_the_breakpoint_it_starts_on(program):
    computer = machine(program)
    one = program.symbols["ONE"]
    computer.run(breakpoints={one})
    computer.run(breakpoints={one})  # the second call of ONE
    assert pc(computer) == one and computer.cpu.datapath.read8("A") == 2  # 0+1, then 2*1


def test_run_counts_instructions(program):
    computer = machine(program)
    result = computer.run(max_instructions=2)
    assert result.instructions == 2 and pc(computer) == program.symbols["LOOP"]


def test_run_without_breakpoints_runs_to_the_end(program):
    computer = machine(program)
    result = computer.run()
    assert result.halted and not result.breakpoint
    assert computer.cpu.datapath.read8("A") == 7  # 0 -> 1 -> 3 -> 7


def web(program) -> WebMachine:
    return WebMachine(rom_from_program(program), labels={a: n for n, a in program.symbols.items()})


def test_step_runs_one_instruction(program):
    m = web(program)
    m.step()
    assert m.state()["PC"] == 3
    m.step()
    assert m.state()["PC"] == program.symbols["LOOP"] and m.state()["B"] == 3


def test_step_over_runs_the_call_to_its_end(program):
    m = web(program)
    m.step(), m.step()
    assert m.step_over() is True  # at CALL TWICE: it runs, the page lets it go
    m.run(100_000, max_seconds=5)
    state = m.state()
    assert state["PC"] == program.symbols["LOOP"] + 3 and m.hit == state["PC"]
    assert m.hit_kind == "step over"
    assert state["A"] == 1 and state["SP"] == 0x4000
    assert m.step_over() is False  # DCR B is not a call: a plain step
    assert m.state()["B"] == 2


def test_step_over_a_recursive_call_waits_for_the_same_depth():
    program = assemble("""
        ORG     0
        LXI     SP,4000H
        MVI     A,3
        CALL    DOWN
AFTER:  HLT
DOWN:   DCR     A               ; calls itself until A is 0
        RZ
        CALL    DOWN
        RET
""")
    m = web(program)
    m.step(), m.step()
    m.step(), m.step()          # into DOWN: DCR A
    m.step()                    # RZ (not taken)
    assert m.state()["PC"] == program.symbols["DOWN"] + 2  # at CALL DOWN, A = 2
    m.step_over()
    m.run(100_000, max_seconds=5)
    state = m.state()
    assert state["PC"] == program.symbols["DOWN"] + 5 and state["A"] == 0
    assert state["SP"] == 0x4000 - 2  # still inside the first DOWN, not a deeper one


def test_breakpoints_toggle_and_stop_run(program):
    m = web(program)
    one = program.symbols["ONE"]
    assert m.toggle_breakpoint(one) is True
    m.run(100_000, max_seconds=5)
    assert m.hit == one and m.state()["PC"] == one and m.hit_kind == "breakpoint"
    m.run(100_000, max_seconds=5)
    assert m.hit == one and m.state()["A"] == 2
    assert m.toggle_breakpoint(one) is False
    m.set_breakpoint(one), m.set_breakpoint(one)
    assert m.breakpoints == {one}
    m.set_breakpoint(one, False)
    m.run(100_000, max_seconds=5)
    assert m.hit is None and m.state()["stopped"]


def test_debug_view(program):
    m = web(program)
    m.toggle_breakpoint(program.symbols["TWICE"])
    m.step(), m.step()
    view = m.debug(memory_start=0, memory_length=32)
    assert view["flags"] == {"S": 0, "Z": 0, "AC": 0, "P": 0, "CY": 0}
    assert view["memory"] == bytes(m.computer.bus.memory[:32])
    assert view["breakpoints"] == [program.symbols["TWICE"]]
    assert view["breakpoint_labels"] == ["TWICE"]
    assert view["next"] == "CALL TWICE"  # with the label, as in the listing
    assert view["label"] == "LOOP"
    texts = [line["text"] for line in view["code"]]
    assert "CALL TWICE" in texts and "JNZ LOOP" in texts
    at_pc = next(line for line in view["code"] if line["address"] == view["PC"])
    assert at_pc["label"] == "LOOP" and at_pc["bytes"] == "CD 0D 00"
    assert view["code"][0]["address"] == 0  # the instructions before PC are there too
    assert view["stack"][0] == m.computer.bus.memory[0x4000] | m.computer.bus.memory[0x4001] << 8


def test_memory_wraps_around():
    m = WebMachine(rom_from_program(assemble(" ORG 0\n DB 1,2,3\n")))
    m.computer.bus.memory[0xFFFF] = 0x99
    assert m.memory(0xFFFF, 3) == bytes([0x99, 1, 2])


def test_the_os_rom_comes_with_its_labels():
    rom, labels = rom_and_labels()
    names = set(labels.values())
    assert {"BOOT", "SHELL", "PUTCHAR", "GETCHAR", "PUTS"} <= names
    assert all(address < 0x2000 for address in labels)
    m = WebMachine(rom, labels={})
    m.load_labels('{"0043": "SYS_PUTS"}')
    assert m.labels == {0x43: "SYS_PUTS"}


def test_a_breakpoint_in_the_os_stops_the_booted_machine():
    m = WebMachine()
    m.run(3_000_000, max_seconds=30)
    putchar = next(a for a, n in m.labels.items() if n == "PUTCHAR")
    m.toggle_breakpoint(putchar)
    m.type_text("HI\n")
    m.run(3_000_000, max_seconds=30)
    assert m.hit == putchar and m.state()["PC"] == putchar
    before = m.state()["PC"]
    m.step()
    assert m.state()["PC"] != before


@pytest.mark.parametrize(("text", "address"), [
    ("0043", 0x43), ("43H", 0x43), ("0x43", 0x43), ("$43", 0x43), (" ffff ", 0xFFFF),
    ("PUTS", 0x0100), ("puts", 0x0100), ("10000", None), ("XYZ", None), ("", None),
])
def test_address_of(text, address):
    m = WebMachine(rom_from_program(assemble(" ORG 0\n HLT\n")), labels={0x0100: "PUTS"})
    assert m.address_of(text) == address


# --- Step out and run to cursor ----------------------------------------------------------

NESTED = """
        ORG     0
        LXI     SP,4000H
        MVI     A,0
        CALL    OUTER
AFTER:  INR     A
        HLT
OUTER:  INR     A
        PUSH    B               ; the stack moves inside the routine
        CALL    INNER
        POP     B
        INR     A
        RET
INNER:  INR     A
        JZ      NEVER
        INR     A
        RNZ                     ; a conditional return that returns
NEVER:  HLT
"""


def test_step_out_runs_to_the_return(program):
    m = web(assemble(NESTED))
    sym = assemble(NESTED).symbols
    m.set_breakpoint(sym["INNER"])
    m.run(100_000, max_seconds=5)
    assert m.state()["PC"] == sym["INNER"]
    m.step_out()
    m.run(100_000, max_seconds=5)
    state = m.state()
    assert m.hit_kind == "step out" and m.hit == state["PC"]
    assert state["PC"] == sym["OUTER"] + 5 and state["A"] == 3  # back in OUTER, at POP B
    m.step_out()
    m.run(100_000, max_seconds=5)
    assert m.state()["PC"] == sym["AFTER"] and m.state()["SP"] == 0x4000


def test_step_out_from_the_middle_of_a_routine_with_pushes():
    m = web(assemble(NESTED))
    sym = assemble(NESTED).symbols
    for _ in range(5):   # LXI, MVI, CALL, INR A, PUSH B: in OUTER with a push done
        m.step()
    assert m.state()["PC"] == sym["OUTER"] + 2 and m.state()["SP"] == 0x4000 - 4
    m.step_out()
    m.run(100_000, max_seconds=5)
    assert m.state()["PC"] == sym["AFTER"] and m.state()["SP"] == 0x4000


def test_step_out_stops_at_a_breakpoint_on_the_way():
    m = web(assemble(NESTED))
    sym = assemble(NESTED).symbols
    m.set_breakpoint(sym["OUTER"])
    m.run(100_000, max_seconds=5)
    m.set_breakpoint(sym["INNER"] + 4)  # inside INNER
    m.step_out()
    m.run(100_000, max_seconds=5)
    assert m.hit == sym["INNER"] + 4 and m.hit_kind == "breakpoint"
    assert m._out is None  # the step out is over


def test_run_to_cursor():
    m = web(assemble(NESTED))
    sym = assemble(NESTED).symbols
    m.run_to(sym["INNER"] + 4)
    m.run(100_000, max_seconds=5)
    assert m.hit == sym["INNER"] + 4 and m.hit_kind == "run to cursor"
    assert m.state()["A"] == 2
    # It is a one-off: running on does not stop there again, and a breakpoint beats it.
    m.run(100_000, max_seconds=5)
    assert m.hit is None and m.state()["stopped"]
    m.reset()
    m.set_breakpoint(sym["OUTER"])
    m.run_to(sym["AFTER"])
    m.run(100_000, max_seconds=5)
    assert m.hit == sym["OUTER"] and m.hit_kind == "breakpoint"


def test_run_to_the_address_pc_is_at_runs_on():
    m = web(assemble(NESTED))
    m.run_to(0)
    m.run(100_000, max_seconds=5)  # PC is at 0 already: that instruction runs first
    assert m.hit is None and m.state()["stopped"]


def test_a_step_cancels_a_pending_goal():
    m = web(assemble(NESTED))
    m.run_to(0x0010)
    m.step()
    assert m._to is None and m.debug()["over"] is False


def test_settle_finishes_the_instruction_in_progress():
    m = web(assemble(NESTED))
    m.run(5, max_seconds=5)  # LXI SP is 10 T-states: this stops in the middle of it
    assert m.computer.cpu.control.index != 0
    m.settle()
    assert m.computer.cpu.control.index == 0
    assert m.state()["PC"] == 3 and m.state()["SP"] == 0x4000 and m.instructions == 1
    m.settle()  # nothing more to do
    assert m.state()["PC"] == 3


def test_computer_run_stop_when():
    computer = machine(assemble(NESTED))
    seen = []
    result = computer.run(stop_when=lambda: seen.append(1) or len(seen) == 3)
    assert result.breakpoint and result.instructions == 3


# --- Editing registers, flags and memory -------------------------------------------------

from web8080.machine import parse_hex  # noqa: E402


@pytest.mark.parametrize(("text", "digits", "value"), [
    ("1F", 2, 0x1F), ("1fh", 2, 0x1F), ("0x1F", 2, 0x1F), ("$1f", 2, 0x1F), (" 0 ", 2, 0),
    ("000FF", 2, 0xFF), ("FFFF", 4, 0xFFFF), ("0100", 4, 0x100), (0x42, 2, 0x42),
])
def test_parse_hex(text, digits, value):
    assert parse_hex(text, digits) == value


@pytest.mark.parametrize(("text", "digits"), [
    ("", 2), ("G1", 2), ("100", 2), ("12345", 4), ("-1", 2), ("1 2", 2), (256, 2), (-1, 2), ("0x", 2),
])
def test_parse_hex_rejects(text, digits):
    with pytest.raises(ValueError):
        parse_hex(text, digits)


def test_set_register_writes_the_real_register():
    m = web(assemble(NESTED))
    assert m.set_register("a", "7F") == 0x7F
    assert m.set_register("H", "20") == 0x20
    assert m.set_register("SP", "0x3000") == 0x3000
    state = m.state()
    assert (state["A"], state["H"], state["SP"]) == (0x7F, 0x20, 0x3000)
    m.step()  # LXI SP,4000H still runs from the new PC
    assert m.state()["SP"] == 0x4000


def test_set_pc_changes_where_the_cpu_goes():
    m = web(assemble(NESTED))
    sym = assemble(NESTED).symbols
    m.set_register("A", "00")
    m.set_register("PC", f"{sym['INNER']:04X}")
    m.step()  # INR A at INNER
    state = m.state()
    assert state["A"] == 1 and state["PC"] == sym["INNER"] + 1
    m.run_to(0x0100)
    m.set_register("PC", "0000")
    assert m._to is None  # a pending goal is dropped


@pytest.mark.parametrize(("name", "value"), [("A", "100"), ("PC", "10000"), ("Q", "1"), ("SP", "xyz"), ("F", "1")])
def test_set_register_rejects_bad_input_and_changes_nothing(name, value):
    m = web(assemble(NESTED))
    before = m.state()
    with pytest.raises(ValueError):
        m.set_register(name, value)
    assert m.state() == before


def test_set_flag_changes_f_and_what_the_cpu_does():
    m = web(assemble(" ORG 0\n JZ 0010H\n HLT\n ORG 0010H\n HLT\n"))
    assert m.debug()["flags"]["Z"] == 0
    m.set_flag("Z", True)
    view = m.debug()
    assert view["flags"]["Z"] == 1 and view["F"] & 0x40 and view["F"] & 0x02  # bit 1 always set
    m.step()
    assert m.state()["PC"] == 0x0010  # JZ jumped because of the flag we set
    m.set_flag("CY", True)
    m.set_flag("Z", False)
    assert m.debug()["flags"] == {"S": 0, "Z": 0, "AC": 0, "P": 0, "CY": 1}
    with pytest.raises(ValueError):
        m.set_flag("X", True)


def test_write_memory_pokes_ram_and_refuses_the_rom():
    m = web(assemble(NESTED))
    assert m.write_memory("2100", "C3") == 0xC3
    assert m.memory(0x2100, 1) == b"\xc3"
    m.write_memory(0xE000, 0x41)
    assert m.screen_text()[0][0] == "A"
    with pytest.raises(ValueError, match="ROM"):
        m.write_memory("0010", "FF")
    with pytest.raises(ValueError):
        m.write_memory("2100", "1FF")
    with pytest.raises(ValueError):
        m.write_memory("12345", "1")
    assert m.memory(0x2100, 1) == b"\xc3"


def test_poking_code_changes_the_program():
    m = web(assemble(" ORG 0\n MVI A,01H\n HLT\n"))
    with pytest.raises(ValueError):
        m.write_memory("0001", "02")  # the ROM: refused
    m.set_register("PC", "2000")
    m.write_memory("2000", "3E")  # MVI A,
    m.write_memory("2001", "99")
    m.step()
    assert m.state()["A"] == 0x99 and m.state()["PC"] == 0x2002


def test_editing_finishes_the_instruction_in_progress_first():
    m = web(assemble(NESTED))
    m.run(5, max_seconds=5)  # in the middle of LXI SP
    m.set_register("B", "55")
    assert m.computer.cpu.control.index == 0 and m.state()["SP"] == 0x4000 and m.state()["B"] == 0x55


# --- Labels of programs loaded from the disk ---------------------------------------------

import json  # noqa: E402

from fs8080.starter import starter_symbols  # noqa: E402
from web8080.machine import programs_json, starter_programs  # noqa: E402


@pytest.fixture(scope="module")
def booted_machine():
    m = WebMachine()
    m.run(3_000_000, max_seconds=30)
    return m


def test_a_program_gets_its_labels_when_it_is_loaded(booted_machine):
    m = booted_machine
    assert m.program() is None and m.address_of("NEXTP") is None
    m.type_text("PRIMES 100\n")
    m.run(5_000_000, max_seconds=30)
    assert m.program() == "PRIMES.COM"
    nextp = next(a for a, n in starter_symbols()["PRIMES.COM"].items() if n == "NEXTP")
    assert m.address_of("nextp") == nextp
    assert m.address_of("PRIMES") == 0x2100  # the entry point is named after the program
    assert m.address_of("PUTCHAR")  # the ROM's names are still there
    # Run it again with a breakpoint on a label of the program.
    m.set_breakpoint(nextp)
    m.type_text("PRIMES 100\n")
    m.run(5_000_000, max_seconds=30)
    assert m.hit == nextp and m.state()["next"] == "LHLD SQUARE"
    view = m.debug()
    assert view["program"] == "PRIMES.COM" and view["label"] == "NEXTP"
    texts = [line["text"] for line in view["code"]]
    assert "JC SHOW" in texts and "CALL CMPHD" in texts
    assert view["breakpoint_labels"] == ["NEXTP"]
    m.clear_breakpoints()
    m.run(5_000_000, max_seconds=30)  # let it finish, back to the prompt
    assert m.hit is None


def test_programs_are_told_apart_by_their_first_bytes(booted_machine):
    m = booted_machine
    for command, name in [("ECHO X", "ECHO.COM"), ("HI", "HI.COM")]:  # (ECHO is 5 bytes: HI's rest stays)
        m.type_text(command + "\n")
        m.run(5_000_000, max_seconds=30)
        assert m.program() == name, command
    # Changing data later in the program does not matter...
    m.write_memory(0x2100 + 30, "FF")
    assert m.program() == "HI.COM"
    # ...but changing its first bytes does: it is not that program any more.
    m.write_memory(0x2100, "00")
    assert m.program() is None and m.address_of("HI") is None
    m.write_memory(0x2100, "21")
    assert m.program() == "HI.COM"


def test_programs_json_round_trips():
    original = starter_programs()
    assert set(original) == set(starter_symbols())
    m = WebMachine(rom_from_program(assemble(" ORG 0\n HLT\n")))
    assert m.programs == {}
    m.load_programs(programs_json())
    assert m.programs == original
    assert all(0x2100 in info["labels"] for info in original.values())
    assert all(len(bytes.fromhex(info["prefix"])) <= 24 for info in original.values())
    json.loads(programs_json())  # (and it is JSON)


def test_the_built_site_has_programs_json(tmp_path):
    import sys
    sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent.parent / "web"))
    import build
    build.build(tmp_path / "site")
    names = json.loads((tmp_path / "site" / "programs.json").read_text())
    assert {"HI.COM", "LIFE.COM", "PRIMES.COM"} <= set(names)
    assert "labels.json" in json.loads((tmp_path / "site" / "build.json").read_text())["files"]
