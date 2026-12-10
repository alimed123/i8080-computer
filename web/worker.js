// Runs the emulator: Pyodide + the project's own Python packages, in a Web Worker so the
// page never freezes (a module worker: it imports pyodide.mjs). The page sends keys, mouse and controls; this sends back frames.
// The debugger lives here too: breakpoints, steps and the code/memory views all come from
// web8080.WebMachine, i.e. from the Python CPU itself.

const PYODIDE_VERSION = "314.0.8";
const PYODIDE_URL = `https://cdn.jsdelivr.net/pyodide/v${PYODIDE_VERSION}/full/`;
const CLOCK_HZ = 2_000_000;      // a real 8080 at 2 MHz
const SLICE_SECONDS = 0.025;     // run at most this long before looking at messages again
const FRAME_MS = 33;             // send the screen at most ~30 times a second

let machine = null;              // web8080.WebMachine (a Python object)
let speed = 1;                   // multiple of 2 MHz; 0 = as fast as possible
let paused = false;
let memoryWindow = { start: 0xE000, length: 512 };  // what the page's memory view shows
let last = 0, lastFrame = 0, lastVideo = null, lastState = 0;
let rate = { cycles: 0, since: 0, hz: 0 };

function status(text) { postMessage({ type: "status", text }); }

async function boot() {
  const t0 = performance.now();
  status("Loading Python (Pyodide)…");
  const { loadPyodide } = await import(PYODIDE_URL + "pyodide.mjs");
  const pyodide = await loadPyodide({ indexURL: PYODIDE_URL });
  status("Loading the 8080…");
  const [zip, rom, disk, labels, programs] = await Promise.all(
    ["i8080.zip", "boot.bin", "disk.img", "labels.json", "programs.json"].map(async (name) => {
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
  machine.load_labels(new TextDecoder().decode(labels));
  machine.load_programs(new TextDecoder().decode(programs));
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
  if (now - lastState > 200) sendDebug(now);
}

// The debugger's view: registers, flags, code around PC, the stack and memoryWindow.
function sendDebug(now = performance.now()) {
  lastState = now;
  const view = machine.debug(memoryWindow.start, memoryWindow.length);
  const state = view.toJs({ dict_converter: Object.fromEntries });
  view.destroy();
  if (now - rate.since > 500) {
    rate.hz = rate.cycles / ((now - rate.since) / 1000);
    rate.cycles = 0; rate.since = now;
  }
  state.hz = paused ? 0 : rate.hz;
  state.paused = paused;
  postMessage({ type: "state", state });
}

function setPaused(value, reason = "") {
  paused = value;
  postMessage({ type: "paused", paused, reason });
}

function loop() {
  const now = performance.now();
  const dt = Math.min(now - last, 100) / 1000;   // after a hidden tab, don't try to catch up
  last = now;
  if (!paused) {
    const budget = speed === 0 ? 50_000_000 : Math.max(1, Math.round(CLOCK_HZ * speed * dt));
    try {
      rate.cycles += machine.run(budget, SLICE_SECONDS);
      const hit = machine.hit;
      if (hit !== undefined && hit !== null) {
        setPaused(true, machine.hit_kind);  // "breakpoint", or "step over" when back from the call
        sendFrame(true);
        sendDebug();
      }
    } catch (error) {
      status("The emulator stopped: " + error);
      setPaused(true, "error");
    }
  }
  sendFrame(false);
  setTimeout(loop, paused ? 50 : 4);
}

// Run a change to the machine (it raises ValueError for a value that is not good) and tell
// the page how it went; the page then gets the new state.
function edit(change) {
  try {
    const result = change();
    if (result && result.destroy) result.destroy();
    postMessage({ type: "edit", ok: true });
  } catch (error) {
    const lines = String(error && error.message || error).trim().split("\n");
    postMessage({ type: "edit", ok: false, error: lines[lines.length - 1].replace(/^\w*Error: /, "") });
  }
  sendFrame(true); sendDebug();
}

self.onmessage = (event) => {
  const msg = event.data;
  if (!machine) return;
  switch (msg.type) {
    case "key": machine.key(msg.key, !!msg.ctrl); break;
    case "type": machine.type_text(msg.text); break;
    case "mouse": machine.mouse(msg.column, msg.row, msg.buttons); break;
    case "speed": speed = msg.speed; break;
    case "pause":
      if (msg.paused) machine.settle();   // stop between two instructions, not in the middle of one
      else machine.cancel();              // "Run" means run: no step over or run to cursor in the way
      setPaused(!!msg.paused); sendDebug();
      break;
    case "reset": machine.reset(); sendFrame(true); sendDebug(); break;
    case "power": machine.power_on(!!msg.freshDisk); sendFrame(true); sendDebug(); break;
    // --- The debugger
    case "step":
      setPaused(true, "step");
      machine.step();
      sendFrame(true); sendDebug();
      break;
    case "stepOver":
      if (machine.step_over()) setPaused(false, "step over");  // run() stops at the return
      else { setPaused(true, "step"); sendFrame(true); }
      sendDebug();
      break;
    case "stepOut":
      machine.step_out();
      setPaused(false, "step out");        // run() stops when the routine has returned
      sendDebug();
      break;
    case "runTo": {
      machine.run_to(msg.address);
      setPaused(false, "run to cursor");
      sendDebug();
      break;
    }
    case "setRegister": edit(() => machine.set_register(msg.name, msg.value)); break;
    case "setFlag": edit(() => machine.set_flag(msg.name, !!msg.on)); break;
    case "poke": edit(() => machine.write_memory(msg.address, msg.value)); break;
    case "breakpoint": {
      const address = typeof msg.address === "number" ? msg.address : machine.address_of(String(msg.address));
      if (address === undefined || address === null) postMessage({ type: "badAddress", text: msg.address });
      else if (msg.set === undefined) machine.toggle_breakpoint(address);
      else machine.set_breakpoint(address, !!msg.set);
      sendDebug();
      break;
    }
    case "clearBreakpoints": machine.clear_breakpoints(); sendDebug(); break;
    case "goto": {  // an address or label typed in the memory view's "Go to" box
      const address = machine.address_of(String(msg.text));
      if (address === undefined || address === null) postMessage({ type: "badAddress", text: msg.text });
      else postMessage({ type: "goto", address });
      break;
    }
    case "memory": {
      memoryWindow = { start: msg.start & 0xFFFF, length: Math.min(4096, msg.length || 512) };
      const proxy = machine.memory(memoryWindow.start, memoryWindow.length);
      const bytes = proxy.toJs(); proxy.destroy();
      postMessage({ type: "memory", start: memoryWindow.start, bytes }, [bytes.buffer]);
      break;
    }
    case "disk": {
      const proxy = machine.disk_bytes();
      const bytes = proxy.toJs(); proxy.destroy();
      postMessage({ type: "disk", bytes }, [bytes.buffer]);
      break;
    }
  }
};

boot().catch((error) => postMessage({ type: "error", text: String(error && error.stack || error) }));
