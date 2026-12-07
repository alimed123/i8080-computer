"""PRIMES.COM and LIFE.COM, the demo programs on the starter disk (os8080/files)."""

import os
import re

import pytest

from cpu8080.screen import SCREEN_START
from fs8080.starter import starter_image
from test_files import boot
from test_shell import type_line

ALIVE = 0x1C  # LIFE draws a live cell as a dot
COLS, ROWS = 80, 24


def primes(n: int) -> list[int]:
    return [k for k in range(2, n + 1) if all(k % d for d in range(2, int(k ** 0.5) + 1))]


@pytest.fixture
def machine():
    return boot(starter_image())


@pytest.mark.parametrize("n", [2, 3, 100, 1000, 2000])
def test_primes_lists_the_primes_up_to_n(machine, n):
    answer = type_line(machine, f"PRIMES {n}")
    *table, _, total = answer.rstrip("\n").split("\n")
    numbers = [int(word) for line in table for word in line.split()]
    assert numbers == primes(n)
    assert total.startswith(f"{len(primes(n))} primes up to {n}.")
    assert all(len(line) == 6 * len(line.split()) for line in table)  # right-aligned columns
    assert all(len(line.split()) == 13 for line in table[:-1])


def test_primes_without_n_goes_to_1000(machine):
    assert "168 primes up to 1000." in type_line(machine, "PRIMES")


@pytest.mark.parametrize("args", ["0", "1", "30001", "65536", "99999", "X", "12A"])
def test_primes_explains_itself_for_a_bad_n(machine, args):
    assert type_line(machine, f"PRIMES {args}").startswith("PRIMES n: the primes from 2 to n")


@pytest.mark.skipif(os.environ.get("CPU8080_SLOW_TESTS") != "1",
                    reason="takes about 20 s; set CPU8080_SLOW_TESTS=1 to run")
def test_primes_goes_up_to_30000(machine):
    machine.console.keys.extend(b"PRIMES 30000\r")
    machine.run(max_cycles=200_000_000, until_idle=True)
    assert "3245 primes up to 30000." in machine.console.output.decode("latin-1")


# --- LIFE ------------------------------------------------------------------------------


def cells(machine) -> set[tuple[int, int]]:
    memory = machine.bus.memory
    return {(r, c) for r in range(ROWS) for c in range(COLS)
            if memory[SCREEN_START + r * COLS + c] == ALIVE}


def status(machine) -> str:
    start = SCREEN_START + ROWS * COLS
    return bytes(b & 0x7F for b in machine.bus.memory[start:start + COLS]).decode("latin-1")


def generation(machine) -> int | None:
    found = re.search(r"generation (\d+)", status(machine))
    return int(found.group(1)) if found else None


def life(alive: set[tuple[int, int]]) -> set[tuple[int, int]]:
    """One generation, on an 80 x 24 grid with dead cells all round it."""
    def neighbours(r, c):
        return sum((r + dr, c + dc) in alive for dr in (-1, 0, 1) for dc in (-1, 0, 1) if dr or dc)
    return {(r, c) for r in range(ROWS) for c in range(COLS)
            if neighbours(r, c) == 3 or (neighbours(r, c) == 2 and (r, c) in alive)}


def run_to_generation(machine, wanted: int, limit: int = 20_000_000) -> None:
    """Run in small slices until the status line shows the wanted generation. The grid
    is drawn before the status line, and the next one takes far longer than a slice to
    work out, so the screen then shows exactly that generation."""
    for _ in range(limit // 20_000):
        if generation(machine) == wanted and status(machine).rstrip().endswith("quit"):
            return
        machine.run(max_cycles=20_000)
    raise AssertionError(f"no generation {wanted}: {status(machine)!r}")


@pytest.fixture
def running_life(machine):
    machine.console.keys.extend(b"LIFE\r")
    run_to_generation(machine, 0)
    return machine


def test_life_starts_from_a_random_soup(running_life):
    alive = cells(running_life)
    assert 0.15 < len(alive) / (COLS * ROWS) < 0.35
    assert f"population {len(alive)}" in status(running_life)
    assert all(b & 0x80 for b in running_life.bus.memory[SCREEN_START + ROWS * COLS:][:COLS])  # inverse


def test_life_follows_conways_rules(running_life):
    for wanted in (1, 2, 3):
        before = cells(running_life)
        run_to_generation(running_life, wanted)
        assert cells(running_life) == life(before), f"generation {wanted}"
        assert f"population {len(life(before))}" in status(running_life)


def test_life_r_starts_a_new_soup_and_other_keys_quit(running_life):
    run_to_generation(running_life, 2)
    running_life.console.keys.extend(b"r")
    run_to_generation(running_life, 0)
    running_life.console.keys.extend(b"q")
    result = running_life.run(max_cycles=5_000_000, until_idle=True)
    assert not result.halted
    assert running_life.console.output.endswith(b"> ")
    assert not cells(running_life)  # the screen was cleared, and the prompt is at the top
    assert bytes(running_life.bus.memory[SCREEN_START:SCREEN_START + 2]) == b"> "
