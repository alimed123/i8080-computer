"""End-to-end check of the browser demo, in headless Chromium.

    pip install playwright && playwright install chromium
    python web/build.py --out _site
    python web/e2e.py _site                       serves _site locally and tests it
    python web/e2e.py --url https://alimed123.github.io/i8080-computer/

It waits for Pyodide and the OS to boot to the shell prompt, types DIR and SUM and checks
the answers, writes and saves a file in EDIT (Ctrl+S), opens FILES and clicks an icon
with the mouse, checks that the icons' frames are drawn without gaps, drives the debugger
(pause, step, a breakpoint by label, step over, the memory view), runs PRIMES and LIFE
from their buttons, and saves screenshots.
"""

import argparse
import functools
import http.server
import sys
import threading
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BOOT_TIMEOUT_MS = 120_000


def serve(directory: Path) -> tuple[str, http.server.ThreadingHTTPServer]:
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args) -> None:
            pass
    handler = functools.partial(Quiet, directory=str(directory))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_address[1]}/", server


def screen(page) -> str:
    return page.evaluate("window.i8080.screenText()")


def wait_for_text(page, text: str, timeout: float = 30) -> str:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        shown = screen(page)
        if text in shown:
            return shown
        time.sleep(0.2)
    raise AssertionError(f"{text!r} never appeared on the screen:\n{screen(page)}")


def wait_for_prompt(page, timeout: float = 30) -> None:
    """Wait until the last line on the screen is the shell's prompt."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        lines = [line for line in screen(page).split("\n") if line.strip()]
        if lines and lines[-1] == ">":
            return
        time.sleep(0.2)
    raise AssertionError(f"no prompt:\n{screen(page)}")


def debug(page) -> dict:
    """The debugger's last view of the CPU (from the Python side, via the worker)."""
    return page.evaluate("window.i8080.debug")


def wait_until(page, condition: str, timeout: float = 30) -> None:
    page.wait_for_function(condition, timeout=timeout * 1000)


# Single-line characters with an arm going down, and with one going up.
DOWN_ARMS, UP_ARMS = "┌┐│├┤┬┼", "└┘│├┤┴┼"


def check_frames(page) -> None:
    """Box-drawing characters must join up: where a line goes down out of one row into the
    next, the canvas pixels right at the boundary between the rows must be lit."""
    rows = screen(page).split("\n")
    pairs = [(r, c) for r in range(len(rows) - 1) for c, ch in enumerate(rows[r])
             if ch in DOWN_ARMS and c < len(rows[r + 1]) and rows[r + 1][c] in UP_ARMS]
    assert pairs, "no vertical lines on the screen to check"
    gaps = page.evaluate("""(pairs) => {
      const canvas = document.getElementById("screen"), ctx = canvas.getContext("2d");
      const dpr = Math.max(1, Math.min(window.devicePixelRatio || 1, 3));  // as app.js draws
      const h = canvas.height / 25, cellW = Math.round(canvas.width / 80 / dpr);
      return pairs.filter(([r, c]) => {
        const x = Math.round((c * cellW + Math.floor(cellW / 2)) * dpr);
        const y = Math.round((r + 1) * h);
        return [y - 1, y].some((yy) => ctx.getImageData(x, yy, 1, 1).data[1] < 120);  // dark: a gap
      });
    }""", pairs)
    assert not gaps, f"gaps in the lines at (row, column) {gaps} of {len(pairs)}"
    print(f"box drawing joins up ({len(pairs)} line crossings between rows checked)")


def check_debugger(page, shots: Path) -> None:
    """Pause, step, breakpoints, step over and the memory view, on the real CPU."""
    page.click("#dbg-run")  # pause
    wait_until(page, "window.i8080.paused === true && document.body.dataset.paused === '1'")
    time.sleep(0.3)
    before = debug(page)
    assert set("A B C D E H L SP PC".split()) <= set(before), before.keys()
    assert set(before["flags"]) == {"S", "Z", "AC", "P", "CY"}, before["flags"]
    page.click("#dbg-step")
    wait_until(page, f"window.i8080.debug.PC !== {before['PC']} || window.i8080.debug.instructions > {before['instructions']}")
    after = debug(page)
    assert after["PC"] != before["PC"], (before["PC"], after["PC"])
    assert after["instructions"] == before["instructions"] + 1, (before["instructions"], after["instructions"])
    assert page.locator("#code li.pc").count() == 1
    assert int(page.locator("#code li.pc").get_attribute("data-address")) == after["PC"]
    print(f"step: PC {before['PC']:04X}H -> {after['PC']:04X}H ({after['next']})")

    # A breakpoint by label: PUTCHAR runs as soon as the shell echoes a key.
    page.fill("#bp-input", "PUTCHAR")
    page.press("#bp-input", "Enter")
    wait_until(page, "window.i8080.debug.breakpoints.length === 1")
    putchar = debug(page)["breakpoints"][0]
    assert "PUTCHAR" in page.inner_text("#bp-list")
    page.locator("#screen").click()
    page.keyboard.type("X")
    page.click("#dbg-run")  # run
    wait_until(page, f"window.i8080.paused === true && window.i8080.debug.PC === {putchar}")
    assert debug(page)["hit"] == putchar
    assert "breakpoint" in page.inner_text("#dbg-status").lower()
    assert page.locator("#code li.pc.bp").count() == 1
    print(f"breakpoint at PUTCHAR ({putchar:04X}H) stops the CPU")

    # Step until a CALL, then step over it: PC lands just after the call.
    for _ in range(40):
        view = debug(page)
        if view["next"].startswith("CALL"):
            break
        page.click("#dbg-step")
        wait_until(page, f"window.i8080.debug.instructions > {view['instructions']}")
    view = debug(page)
    assert view["next"].startswith("CALL"), view["next"]
    size = next(line["size"] for line in view["code"] if line["address"] == view["PC"])
    page.click("#dbg-over")
    wait_until(page, f"window.i8080.paused === true && window.i8080.debug.PC === {view['PC'] + size}")
    assert debug(page)["SP"] == view["SP"]
    print(f"step over {view['next']} works")

    # Run to cursor: Alt+click a line a few instructions on, and the CPU stops exactly there.
    # (Here PC is just before a RET, so the line after it is not reached; use the next one.)
    view = debug(page)
    target = next(line["address"] for line in view["code"] if line["address"] > view["PC"])
    page.locator(f"#code li[data-address='{target}']").click(modifiers=["Alt"])
    wait_until(page, f"window.i8080.paused === true && window.i8080.debug.PC === {target}")
    assert debug(page)["hit_kind"] == "run to cursor"
    print(f"run to cursor ({target:04X}H) works")
    # The right-click menu: Toggle breakpoint (twice) and Show in memory.
    other = debug(page)["code"][-1]["address"]
    line = page.locator(f"#code li[data-address='{other}']")
    for expected in (2, 1):
        line.click(button="right")
        assert page.locator("#menu").is_visible()
        page.locator("#menu li[data-action='breakpoint']").click()
        wait_until(page, f"window.i8080.debug.breakpoints.length === {expected}")
    line.click(button="right")
    page.locator("#menu li[data-action='memory']").click()
    wait_until(page, f"[...document.querySelectorAll('#mem-rows .mem-row .a')].some((e) => e.textContent === '{other // 16 * 16:04X}')")
    print("the context menu works")

    # Step out: back to the caller of the routine we are in.
    before = debug(page)
    page.click("#dbg-out")
    wait_until(page, f"window.i8080.paused === true && window.i8080.debug.SP > {before['SP']}")
    after = debug(page)
    assert after["hit_kind"] == "step out" and after["PC"] != before["PC"], after["hit_kind"]
    print(f"step out: {before['PC']:04X}H -> {after['PC']:04X}H, SP {before['SP']:04X}H -> {after['SP']:04X}H")

    # The memory view: jump to the program area and see the bytes there.
    page.fill("#mem-input", "2100")
    page.press("#mem-input", "Enter")
    wait_until(page, "[...document.querySelectorAll('#mem-rows .mem-row .a')].some((e) => e.textContent === '2100')")
    page.click("button[data-goto='PC']")
    wait_until(page, "document.querySelectorAll('#mem .b.pc').length > 0")
    print("memory view: go to an address, and PC is marked")
    check_editing(page)
    page.locator("#debugger").screenshot(path=str(shots / "web-debugger.png"))
    page.screenshot(path=str(shots / "web-debugger-page.png"))

    page.click("#bp-list .chip button")  # remove the breakpoint
    wait_until(page, "window.i8080.debug.breakpoints.length === 0")
    page.keyboard.press("F8")  # run again
    wait_until(page, "window.i8080.paused === false")
    page.locator("#screen").click()
    page.keyboard.press("Backspace")  # (the X typed above)
    wait_for_prompt(page)
    print("debugger works")


def wait_message(page, text: str) -> None:
    wait_until(page, f"!document.getElementById('dbg-msg').hidden && document.getElementById('dbg-msg').textContent.includes({text!r})")


def check_editing(page) -> None:
    """Edit a register, a flag and a memory byte; a bad value is refused with a message."""
    page.click("#dbg-run") if not page.evaluate("window.i8080.paused") else None
    wait_until(page, "window.i8080.paused === true")
    # A register: click it, type a value, Enter.
    page.locator(".reg[data-reg='B']").click()
    page.keyboard.type("5a")
    page.keyboard.press("Enter")
    wait_until(page, "window.i8080.debug.B === 0x5A")
    assert page.locator(".reg[data-reg='B'] .v").inner_text() == "5A"
    # Too many digits: refused, with a message, and nothing changes.
    page.locator(".reg[data-reg='C']").click()
    c = debug(page)["C"]
    page.keyboard.type("123")
    page.keyboard.press("Enter")
    wait_message(page, "more than 2 hex digits")
    assert debug(page)["C"] == c
    page.keyboard.press("Escape")
    # A 16-bit register, and a flag.
    page.locator(".reg[data-reg='SP']").click()
    page.keyboard.type("12345")
    page.keyboard.press("Enter")
    wait_message(page, "more than 4 hex digits")
    page.keyboard.press("Escape")
    z = debug(page)["flags"]["Z"]
    page.click("button[data-flag='Z']")
    wait_until(page, f"window.i8080.debug.flags.Z === {1 - z}")
    page.click("button[data-flag='Z']")
    wait_until(page, f"window.i8080.debug.flags.Z === {z}")
    # Memory: poke two bytes in a row at 3000H (RAM), the second by the editor moving on.
    page.fill("#mem-input", "3000")
    page.press("#mem-input", "Enter")
    page.wait_for_selector("#mem .b[data-address='12288']")
    page.locator("#mem .b[data-address='12288']").click()
    page.keyboard.type("de")
    page.keyboard.press("Enter")
    page.wait_for_selector("#mem input.mem-input-cell[data-address='12289']")
    page.keyboard.type("AD")
    page.keyboard.press("Enter")
    page.wait_for_selector("#mem input.mem-input-cell[data-address='12290']")  # on to the next byte
    page.keyboard.press("Escape")
    wait_until(page, "[...document.querySelectorAll('#mem .b')].filter((e) => e.dataset.address === '12288' || e.dataset.address === '12289').map((e) => e.textContent).join() === 'DE,AD'")
    # The ROM refuses.
    page.fill("#mem-input", "0010")
    page.press("#mem-input", "Enter")
    page.wait_for_selector("#mem .b[data-address='16']")
    page.locator("#mem .b[data-address='16']").click()
    page.keyboard.type("ff")
    page.keyboard.press("Enter")
    wait_message(page, "ROM")
    page.keyboard.press("Escape")
    # (Poking the registers of a running OS leaves it in a state it would not reach by itself.)
    page.click("#dbg-reset")
    print("editing registers, flags and memory works")


def check_program_labels(page) -> None:
    """PRIMES is in memory at 2100H: the debugger knows its labels, and a breakpoint can use them."""
    page.fill("#bp-input", "NEXTP")  # a label of PRIMES.ASM, not of the ROM
    page.press("#bp-input", "Enter")
    wait_until(page, "window.i8080.debug.breakpoints.length === 1")
    nextp = debug(page)["breakpoints"][0]
    assert "NEXTP" in page.inner_text("#bp-list")
    page.click("button[data-run='PRIMES 2000']")
    wait_until(page, f"window.i8080.paused === true && window.i8080.debug.PC === {nextp}", timeout=60)
    view = debug(page)
    assert view["program"] == "PRIMES.COM", view["program"]
    assert "NEXTP" in page.inner_text("#next") and "PRIMES.COM" in page.inner_text("#next")
    assert "NEXTP:" in page.inner_text("#code"), page.inner_text("#code")
    print(f"PRIMES.COM's labels: stopped at NEXTP ({nextp:04X}H)")
    page.click("#bp-list button")  # remove the breakpoint
    wait_until(page, "window.i8080.debug.breakpoints.length === 0")
    page.click("#dbg-run")
    wait_for_text(page, "303 primes up to 2000.", timeout=60)


def check_programs(page, shots: Path) -> None:
    """PRIMES, GUESS and LIFE, from the starter disk, started with their buttons."""
    page.click("button[data-run='PRIMES 2000']")
    wait_for_text(page, "303 primes up to 2000.", timeout=60)
    print("PRIMES works")
    page.screenshot(path=str(shots / "web-primes.png"))
    check_program_labels(page)
    page.click("button[data-run='GUESS']")
    wait_for_text(page, "Your guess (Q quits)?", timeout=30)
    page.locator("#screen").click()
    page.keyboard.type("50")
    page.keyboard.press("Enter")
    wait_for_text(page, "Too ", timeout=30)
    page.keyboard.type("q")
    wait_for_text(page, "The number was ", timeout=30)
    wait_for_prompt(page)
    print("GUESS works")
    page.click("button[data-run='LIFE']")
    wait_for_text(page, "generation 3", timeout=90)
    print("LIFE works")
    page.screenshot(path=str(shots / "web-life.png"))
    page.locator("#screen").click()
    page.keyboard.type("q")
    wait_for_prompt(page)


def check(url: str, shots: Path) -> None:
    shots.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: m.type == "error" and errors.append(m.text))
        started = time.monotonic()
        page.goto(url)
        page.wait_for_selector("body[data-ready='1']", timeout=BOOT_TIMEOUT_MS)
        boot = wait_for_text(page, "for a list of commands.\n>")  # (the screen text has no trailing spaces)
        print(f"booted to the prompt in {time.monotonic() - started:.1f} s")
        assert "8080 OS" in boot, boot

        canvas = page.locator("#screen")
        canvas.click()
        page.keyboard.type("DIR")
        page.keyboard.press("Enter")
        listing = wait_for_text(page, "file(s)")
        for name in ("README.TXT", "HI.COM", "EDIT.COM"):
            assert name in listing, listing
        print("DIR works")
        page.keyboard.type("SUM 100")
        page.keyboard.press("Enter")
        wait_for_text(page, "Sum of 1 to 100 = 5050")
        print("SUM works")
        time.sleep(0.8)  # let the register panel update
        page.screenshot(path=str(shots / "web-shell.png"))

        # The editor: type, Ctrl+S saves, Esc leaves; the file is then on the disk.
        page.keyboard.type("EDIT NOTES.TXT")
        page.keyboard.press("Enter")
        time.sleep(1.0)
        page.keyboard.type("Hello from the browser")
        time.sleep(0.5)
        page.screenshot(path=str(shots / "web-edit.png"))
        page.keyboard.press("Control+s")
        time.sleep(0.5)
        page.keyboard.press("Escape")
        wait_for_prompt(page)
        page.keyboard.type("TYPE NOTES.TXT")
        page.keyboard.press("Enter")
        wait_for_text(page, "Hello from the browser")
        print("EDIT, Ctrl+S and TYPE work")

        page.keyboard.type("FILES")
        page.keyboard.press("Enter")
        wait_for_text(page, "Click a file")
        time.sleep(0.3)
        page.screenshot(path=str(shots / "web-files.png"))
        check_frames(page)
        # Double-check the mouse: click the HI.COM icon's name, which runs HI.
        box = canvas.bounding_box()
        rows = screen(page).split("\n")
        row = next(i for i, line in enumerate(rows) if "HI.COM" in line)
        column = rows[row].index("HI.COM") + 2
        x = box["x"] + (column + 0.5) * box["width"] / 80
        y = box["y"] + (row + 0.5) * box["height"] / 25
        page.mouse.move(x, y)
        time.sleep(0.2)
        page.mouse.down()
        time.sleep(0.1)
        page.mouse.up()
        wait_for_text(page, "Hi! I was loaded from the disk.")
        print("mouse click in FILES works")
        page.screenshot(path=str(shots / "web-mouse.png"))
        page.keyboard.press("x")  # back to the icons...
        wait_for_text(page, "Click a file")
        page.keyboard.press("Escape")  # ...and to the shell
        wait_for_prompt(page)
        hz = page.evaluate("document.getElementById('meter').textContent")
        print("meter:", hz)

        check_debugger(page, shots)
        check_programs(page, shots)
        browser.close()
    real = [e for e in errors if "favicon" not in e]
    assert not real, real
    print("OK", url)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("site", nargs="?", type=Path, help="a built site to serve and test")
    parser.add_argument("--url", help="test this URL instead")
    parser.add_argument("--shots", type=Path, default=Path("e2e-screenshots"))
    args = parser.parse_args()
    if args.url:
        check(args.url, args.shots)
    elif args.site:
        url, server = serve(args.site)
        try:
            check(url, args.shots)
        finally:
            server.shutdown()
    else:
        parser.error("give a site directory or --url")


if __name__ == "__main__":
    sys.exit(main())
