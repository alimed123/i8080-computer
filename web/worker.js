// Runs the emulator: Pyodide + the project's own Python packages, in a Web Worker so the
// page never freezes (a module worker: it imports pyodide.mjs). The page sends keys, mouse and controls; this sends back frames.

const PYODIDE_VERSION = "314.0.8";
const PYODIDE_URL = `https://cdn.jsdelivr.net/pyodide/v${PYODIDE_VERSION}/full/`;
const CLOCK_HZ = 2_000_000;      // a real 8080 at 2 MHz
const SLICE_SECONDS = 0.025;     // run at most this long before looking at messages again
const FRAME_MS = 33;             // send the screen at most ~30 times a second

let machine = null;              // web8080.WebMachine (a Python object)
let speed = 1;                   // multiple of 2 MHz; 0 = as fast as possible
let paused = false;
let last = 0, lastFrame = 0, lastVideo = null, lastState = 0;
let rate = { cycles: 0, since: 0, hz: 0 };

function status(text) { postMessage({ type: "status", text }); }

async function boot() {
  const t0 = performance.now();
  status("Loading Python (Pyodide)…");
  const { loadPyodide } = await import(PYODIDE_URL + "pyodide.mjs");
  const pyodide = await loadPyodide({ indexURL: PYODIDE_URL });
  status("Loading the 8080…");
  const [zip, rom, disk] = await Promise.all(
    ["i8080.zip", "boot.bin", "disk.img"].map(async (name) => {
      const response = await fetch(name, { cache: "no-cache" });
      if (!response.ok) throw new Error(`${name}: HTTP ${response.status}`);
      return response.arrayBuffer();
    }));
  pyodide.unpackArchive(zip, "zip", { extractDir: "/home/pyodide/i8080" });
  pyodide.runPython("import sys; sys.path.insert(0, '/home/pyodide/i8080')");
  const web8080 = pyodide.pyimport("web8080.machine");
  globalThis.pyodide = pyodide;
  pyodide.globals.set("rom_buffer", new Uint8Array(rom));
  pyodide.globals.set("disk_buffer", new Uint8Array(disk));
  machine = pyodide.runPython(`
from web8080 import WebMachine
WebMachine(bytes(rom_buffer.to_py()), bytes(disk_buffer.to_py()))
`);
  const glyphs = web8080.glyphs().toJs();
  postMessage({ type: "ready", glyphs, seconds: (performance.now() - t0) / 1000,
                python: pyodide.runPython("import sys; sys.version.split()[0]") });
  last = performance.now();
  rate.since = last;
  loop();
}

function sendFrame(force) {
  const now = performance.now();
  if (!force && now - lastFrame < FRAME_MS) return;
  lastFrame = now;
  const proxy = machine.video();
  const video = proxy.toJs();
  proxy.destroy();
  let changed = force || !lastVideo || video.length !== lastVideo.length;
  if (!changed) for (let i = 0; i < video.length; i++) if (video[i] !== lastVideo[i]) { changed = true; break; }
  if (changed) { lastVideo = video.slice(); postMessage({ type: "frame", video }, [video.buffer]); }
  if (now - lastState > 200) {
    lastState = now;
    const st = machine.state();
    const state = st.toJs({ dict_converter: Object.fromEntries });
    st.destroy();
    if (now - rate.since > 500) {
      rate.hz = rate.cycles / ((now - rate.since) / 1000);
      rate.cycles = 0; rate.since = now;
    }
    state.hz = rate.hz;
    postMessage({ type: "state", state });
  }
}

function loop() {
  const now = performance.now();
  const dt = Math.min(now - last, 100) / 1000;   // after a hidden tab, don't try to catch up
  last = now;
  if (!paused) {
    const budget = speed === 0 ? 50_000_000 : Math.max(1, Math.round(CLOCK_HZ * speed * dt));
    try {
      rate.cycles += machine.run(budget, SLICE_SECONDS);
    } catch (error) {
      status("The emulator stopped: " + error);
      paused = true;
    }
  }
  sendFrame(false);
  setTimeout(loop, paused ? 50 : 4);
}

self.onmessage = (event) => {
  const msg = event.data;
  if (!machine) return;
  switch (msg.type) {
    case "key": machine.key(msg.key, !!msg.ctrl); break;
    case "type": machine.type_text(msg.text); break;
    case "mouse": machine.mouse(msg.column, msg.row, msg.buttons); break;
    case "speed": speed = msg.speed; break;
    case "pause": paused = msg.paused; break;
    case "reset": machine.reset(); sendFrame(true); break;
    case "power": machine.power_on(!!msg.freshDisk); sendFrame(true); break;
    case "disk": {
      const proxy = machine.disk_bytes();
      const bytes = proxy.toJs(); proxy.destroy();
      postMessage({ type: "disk", bytes }, [bytes.buffer]);
      break;
    }
  }
};

boot().catch((error) => postMessage({ type: "error", text: String(error && error.stack || error) }));
