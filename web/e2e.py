"""End-to-end check of the browser demo, in headless Chromium.

    pip install playwright && playwright install chromium
    python web/build.py --out _site
    python web/e2e.py _site                       serves _site locally and tests it
    python web/e2e.py --url https://alimed123.github.io/i8080-computer/

It waits for Pyodide and the OS to boot to the shell prompt, types DIR and SUM and checks
the answers, writes and saves a file in EDIT (Ctrl+S), opens FILES and clicks an icon
with the mouse, and saves screenshots.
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
        page.screenshot(path=str(shots / "web-files.png"))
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
        hz = page.evaluate("document.getElementById('meter').textContent")
        print("meter:", hz)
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
