"""Record the debugger in the browser demo as docs/images/debugger.gif.

    python web/build.py --out _site
    python tools/record_debugger.py _site            needs playwright, pillow and ffmpeg

Drives the built site in headless Chromium: pause and step, a breakpoint at PUTCHAR that
stops the CPU when a key is typed, step over and step out, then LIFE, paused inside its own
code (with its labels). Takes a picture of the debugger and the screen after each step,
and ffmpeg makes them into a small GIF (about 0.6 MB).
"""

import argparse
import io
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "web"))

from e2e import serve, wait_for_text  # noqa: E402
from PIL import Image  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

SCALE = 0.72
W, H = 1750, 744   # the debugger and the screen side by side, before scaling


class Recorder:
    def __init__(self, page, folder: Path) -> None:
        self.page, self.folder, self.durations = page, folder, []

    def snap(self, ms: int, note: str) -> None:
        """A picture of the debugger and the screen, shown for `ms` milliseconds."""
        time.sleep(0.35)  # let the page draw what the last step changed
        debugger = Image.open(io.BytesIO(self.page.locator("#debugger").screenshot())).convert("RGB")
        screen = Image.open(io.BytesIO(self.page.locator(".screen-wrap").screenshot())).convert("RGB")
        image = Image.new("RGB", (W, H), (13, 17, 23))
        image.paste(debugger, (10, 10))
        image.paste(screen, (debugger.width + 20, 10))
        image = image.resize((round(W * SCALE), round(H * SCALE)), Image.LANCZOS)
        image.save(self.folder / f"f{len(self.durations):02d}.png")
        self.durations.append(ms)
        print(f"{len(self.durations):2d}  {note}")

    def paused(self, condition: str = "true") -> None:
        self.page.wait_for_function(f"window.i8080.paused === true && ({condition})", timeout=60_000)

    def instructions(self) -> int:
        return self.page.evaluate("window.i8080.debug.instructions")

    def after(self, key: str) -> None:
        """Press a stepping key and wait for the CPU to have moved on and stopped."""
        n = self.instructions()
        self.page.keyboard.press(key)
        self.paused(f"window.i8080.debug.instructions > {n}")


def record(url: str, folder: Path) -> list[int]:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900}, device_scale_factor=1)
        page.goto(url)
        page.wait_for_selector("body[data-ready='1']", timeout=120_000)
        wait_for_text(page, "for a list of commands.\n>")
        time.sleep(1)
        rec = Recorder(page, folder)
        rec.snap(1000, "running")
        page.keyboard.press("F8")                      # pause
        rec.paused()
        rec.snap(1100, "paused")
        for _ in range(3):
            rec.after("F11")
            rec.snap(650, "step")
        page.fill("#bp-input", "PUTCHAR")
        page.press("#bp-input", "Enter")
        page.wait_for_function("window.i8080.debug.breakpoints.length === 1")
        rec.snap(1000, "breakpoint set")
        page.locator("#screen").click()
        page.keyboard.press("F8")                      # run
        page.keyboard.type("S")                        # the shell echoes it with PUTCHAR
        rec.paused("window.i8080.debug.hit !== null")
        rec.snap(1600, "breakpoint hit")
        for _ in range(2):
            rec.after("F10")
            rec.snap(700, "step over")
        rec.after("Shift+F11")
        rec.snap(1100, "step out")
        page.click("#bp-list button")                  # remove the breakpoint
        page.wait_for_function("window.i8080.debug.breakpoints.length === 0")
        page.locator("#screen").click()
        page.keyboard.press("F8")
        page.keyboard.type("UM 100")
        page.keyboard.press("Enter")
        wait_for_text(page, "Sum of 1 to 100 = 5050")
        rec.snap(1000, "SUM 100")
        page.select_option("#speed", "0")              # as fast as possible
        page.click("button[data-run='LIFE']")
        for generation in (2, 6, 12):
            wait_for_text(page, f"generation {generation}", 120)
            rec.snap(900, f"LIFE, generation {generation}")
        page.keyboard.press("F8")
        rec.paused()
        rec.snap(2200, "LIFE paused, with its own labels")
        browser.close()
    return rec.durations


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("site", type=Path, help="the built site (web/build.py --out)")
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "images" / "debugger.gif")
    args = parser.parse_args()
    if not shutil.which("ffmpeg"):
        raise SystemExit("ffmpeg is needed to make the GIF")
    url, server = serve(args.site)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            durations = record(url, folder)
            lines = "".join(f"file 'f{i:02d}.png'\nduration {ms / 1000}\n" for i, ms in enumerate(durations))
            (folder / "list.txt").write_text(lines + f"file 'f{len(durations) - 1:02d}.png'\n")
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-i", "list.txt", "-vf",
                            "fps=10,split[a][b];[a]palettegen=max_colors=64:stats_mode=diff[p];"
                            "[b][p]paletteuse=dither=none:diff_mode=rectangle", "-loop", "0",
                            str(args.out.resolve())], cwd=folder, check=True)
    finally:
        server.shutdown()
    print(f"wrote {args.out} ({args.out.stat().st_size / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()
