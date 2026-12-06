"""Interrupts: the CPU's side (as in the 8080 datasheet), and the controller and timer."""

from itertools import groupby

from cpu8080.bus import Bus
from cpu8080.computer import Computer
from cpu8080.cpu import CPU
from cpu8080.interrupts import (
    INTERRUPT_MASK,
    INTERRUPT_PENDING,
    RST_1,
    RST_2,
    RST_7,
    SOURCE_KEYBOARD,
    SOURCE_MOUSE,
    SOURCE_TIMER,
    T_STATES_PER_MS,
    TIMER_PERIOD,
)
from cpu8080.signals import BusCycle

EI, DI, NOP, HLT, RET = 0xFB, 0xF3, 0x00, 0x76, 0xC9
IN_KEY = (0xDB, 0x01)  # IN 01H: take the key


def machine(program: dict[int, list[int]], mask: int = SOURCE_KEYBOARD) -> Computer:
    """A computer with bytes placed at the given addresses (all RAM) and a mask set."""
    computer = Computer(rom_size=0)
    for address, data in program.items():
        computer.bus.load(address, bytes(data))
    computer.bus.interrupts.mask = mask
    return computer


def ticks_until_halted(cpu: CPU, limit: int = 1_000):
    ticks = []
    while not cpu.halted and len(ticks) < limit:
        ticks.append(cpu.tick())
    return ticks


# --- The CPU's side ------------------------------------------------------------------


def test_an_interrupt_runs_rst_through_an_inta_cycle():
    computer = machine({0x0000: [EI, NOP, NOP, HLT], 0x0010: [HLT]})
    computer.console.keys.append(ord("k"))  # INTR is high from the start
    ticks = ticks_until_halted(computer.cpu)
    regs = computer.cpu.datapath.regs
    # EI does not let the interrupt in; the NOP after it does. So it comes before 0002H.
    assert regs.read16("PC") == 0x0011                        # in the handler at 0010H (RST 2)
    assert computer.bus.memory[0xFFFE:0x10000] == b"\x02\x00"  # return address 0002H
    assert not computer.cpu.datapath.inte                     # taking it turned INTE off
    rst = [t for t in ticks if t.bus is BusCycle.INT_ACK]
    assert [(t.m, t.t) for t in rst] == [(1, 1), (1, 2), (1, 3), (1, 4), (1, 5)]
    assert [t.strobe for t in rst[:3]] == [None, "INTA", "INTA"]
    assert {t.address for t in rst[:3]} == {0x0002}           # PC out, but not incremented
    assert rst[2].data == RST_2                               # the opcode came from the device
    start = ticks.index(rst[0])
    kinds = [(bus, len(list(group))) for (_, bus), group in
             groupby(ticks[start:start + 11], lambda t: (t.m, t.bus))]
    assert kinds == [(BusCycle.INT_ACK, 5), (BusCycle.STACK_WRITE, 3), (BusCycle.STACK_WRITE, 3)]


def test_no_interrupt_with_inte_off():
    computer = machine({0x0000: [NOP, NOP, HLT]})
    computer.console.keys.append(ord("k"))
    result = computer.run(max_cycles=10_000)
    assert result.halted  # HLT with interrupts off: stopped for good
    assert computer.cpu.datapath.regs.read16("PC") == 0x0003


def test_di_turns_them_off_again():
    computer = machine({0x0000: [EI, DI, NOP, HLT]})
    computer.console.keys.append(ord("k"))
    assert computer.run(max_cycles=10_000).halted
    assert computer.cpu.datapath.regs.read16("PC") == 0x0004


def test_masked_sources_do_not_interrupt():
    computer = machine({0x0000: [EI, NOP, NOP, HLT]}, mask=SOURCE_TIMER)
    computer.console.keys.append(ord("k"))
    computer.run(max_cycles=10_000)
    assert computer.cpu.datapath.regs.read16("PC") == 0x0004  # the HLT; no RST


def test_an_interrupt_wakes_hlt_and_ret_comes_back_after_it():
    computer = machine({
        0x0000: [EI, HLT, 0x3E, 42, DI, HLT],  # EI / HLT / MVI A,42 / DI / HLT
        0x0010: [*IN_KEY, EI, RET],            # the handler: take the key, EI / RET
    })
    computer.run(max_cycles=10_000, until_idle=True)
    assert computer.cpu.halted and computer.cpu.datapath.inte  # waiting in HLT
    assert computer.cpu.datapath.regs.read16("PC") == 0x0002
    computer.console.keys.append(ord("k"))
    result = computer.run(max_cycles=10_000)
    assert result.halted
    assert computer.cpu.datapath.a == 42                       # it went on after the HLT
    assert computer.bus.memory[0xFFFE:0x10000] == b"\x02\x00"  # the return address: after HLT


def test_the_timer_comes_before_the_keyboard():
    computer = machine({0x0000: [EI, NOP, HLT]}, mask=SOURCE_TIMER | SOURCE_KEYBOARD)
    computer.console.keys.append(ord("k"))
    computer.bus.interrupts.timer.start(1, now=0)
    computer.cpu.cycles = T_STATES_PER_MS  # the timer has just ticked
    assert computer.bus.acknowledge_interrupt() == RST_1
    assert computer.bus.acknowledge_interrupt() == RST_2  # the timer's request was taken


def test_inta_with_nothing_answering_reads_rst_7():
    assert Bus().acknowledge_interrupt() == RST_7


# --- The timer and the ports ---------------------------------------------------------


def test_timer_ticks_every_period_and_lost_ticks_do_not_pile_up():
    bus = Bus()
    now = 0
    bus.time = lambda: now
    bus.write_io(TIMER_PERIOD, 2)  # every 2 ms = 4,000 T-states
    now = 3_999
    assert not bus.read_io(INTERRUPT_PENDING) & SOURCE_TIMER
    now = 4_000
    assert bus.read_io(INTERRUPT_PENDING) & SOURCE_TIMER
    now = 40_000  # nine more ticks went by while the first was still pending...
    bus.write_io(INTERRUPT_PENDING, SOURCE_TIMER)  # ...take it...
    assert not bus.read_io(INTERRUPT_PENDING) & SOURCE_TIMER  # ...and there is no backlog
    now = 44_000
    assert bus.read_io(INTERRUPT_PENDING) & SOURCE_TIMER


def test_ports_read_back():
    bus = Bus()
    bus.write_io(INTERRUPT_MASK, 0xFF)
    assert bus.read_io(INTERRUPT_MASK) == SOURCE_TIMER | SOURCE_KEYBOARD | SOURCE_MOUSE
    bus.write_io(TIMER_PERIOD, 25)
    assert bus.read_io(TIMER_PERIOD) == 25
    bus.write_io(TIMER_PERIOD, 0)  # stopped
    assert bus.interrupts.next_event() == float("inf")
    bus.console.keys.append(1)
    assert bus.read_io(INTERRUPT_PENDING) == SOURCE_KEYBOARD


# --- Waiting in HLT goes faster, but changes nothing ----------------------------------


def accept_times(computer: Computer) -> list[int]:
    """Record the T-state of every interrupt the CPU accepts from now on."""
    times: list[int] = []
    accept = computer.cpu._accept_interrupt

    def recording_accept() -> None:
        times.append(computer.cpu.cycles)
        accept()

    computer.cpu._accept_interrupt = recording_accept  # type: ignore[method-assign]
    return times


def test_skipping_through_hlt_gives_the_same_machine_as_ticking():
    # A timer handler that counts ticks at 3000H; the main program waits in HLT forever.
    program = {
        0x0000: [0xC3, 0x40, 0x00],                     # JMP 0040H
        0x0008: [0x21, 0x00, 0x30, 0x34, EI, RET],      # RST 1: LXI H,3000H / INR M / EI / RET
        0x0040: [0x31, 0x00, 0x00,                      # LXI SP,0000H
                 0x3E, 1, 0xD3, 0x0A,                   # MVI A,1 / OUT 0AH: a tick every 1 ms
                 EI, HLT, 0xC3, 0x48, 0x00],            # EI / 0048: HLT / JMP 0048H
    }
    fast, slow = machine(program, SOURCE_TIMER), machine(program, SOURCE_TIMER)
    fast_accepts, slow_accepts = accept_times(fast), accept_times(slow)
    cycles = 25 * T_STATES_PER_MS + 123
    fast.run(max_cycles=cycles)
    for _ in range(cycles):
        slow.cpu.tick()
    # Every interrupt is taken in exactly the same T-state either way...
    assert len(fast_accepts) == 25
    assert fast_accepts == slow_accepts
    # ...so the machines end up the same.
    assert fast.cpu.cycles == slow.cpu.cycles == cycles
    assert fast.bus.memory[0x3000] == slow.bus.memory[0x3000] == 25
    assert fast.bus.memory == slow.bus.memory
    assert fast.cpu.datapath.r8 == slow.cpu.datapath.r8
    assert fast.cpu.control.index == slow.cpu.control.index
