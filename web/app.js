// The page: draws the 8080's screen on a canvas and passes keys and the mouse to the
// emulator, which runs in worker.js (Pyodide + the project's Python packages).
"use strict";

const COLUMNS = 80, ROWS = 25, HIDDEN = 0xFF, INVERSE = 0x80;
const FG = "#d8f8d8", BG = "#101418", CURSOR = "#5f8f5f";
const FONT_FAMILY = '"DejaVu Sans Mono", "Cascadia Mono", Consolas, Menlo, "Liberation Mono", monospace';
const FONT_PX = 16;
const NAMED_KEYS = new Set(["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Home", "End",
  "PageUp", "PageDown", "Delete", "Enter", "Backspace", "Tab", "Escape"]);

const $ = (id) => document.getElementById(id);
const canvas = $("screen"), ctx = canvas.getContext("2d");
const worker = new Worker("worker.js", { type: "module" });
let glyphs = null, video = null, cell = null, ready = false;
let prevState = {};

// --- Drawing ----------------------------------------------------------------------

function setupCanvas() {
  const dpr = Math.max(1, Math.min(window.devicePixelRatio || 1, 3));
  ctx.font = `${FONT_PX}px ${FONT_FAMILY}`;
  const width = Math.ceil(ctx.measureText("M").width);
  cell = { w: width, h: Math.round(FONT_PX * 1.25), dpr };
  canvas.width = COLUMNS * cell.w * dpr;
  canvas.height = ROWS * cell.h * dpr;
  canvas.style.aspectRatio = `${COLUMNS * cell.w} / ${ROWS * cell.h}`;
  draw();
}

function draw() {
  const { w, h, dpr } = cell;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.fillStyle = BG;
  ctx.fillRect(0, 0, COLUMNS * w, ROWS * h);
  if (!video || !glyphs) return;
  ctx.font = `${FONT_PX}px ${FONT_FAMILY}`;
  ctx.textBaseline = "middle";
  const base = COLUMNS * ROWS;
  const [curCol, curRow, mouseCol, mouseRow, pointer] = video.subarray(base, base + 5);
  for (let r = 0; r < ROWS; r++) {
    for (let c = 0; c < COLUMNS; c++) {
      const byte = video[r * COLUMNS + c];
      let inverse = (byte & INVERSE) !== 0;
      if (pointer && r === mouseRow && c === mouseCol) inverse = !inverse;  // the screen hardware draws the pointer
      const x = c * w, y = r * h;
      const atCursor = curCol !== HIDDEN && r === curRow && c === curCol;
      if (inverse || atCursor) {
        ctx.fillStyle = inverse ? FG : CURSOR;
        ctx.fillRect(x, y, w, h);
      }
      const ch = glyphs[byte & 0x7F];
      if (ch !== " ") {
        ctx.fillStyle = inverse ? BG : FG;
        ctx.fillText(ch, x, y + h / 2 + 1, w);
      }
    }
  }
}

// --- Panels -----------------------------------------------------------------------

const hex = (v, n) => v.toString(16).toUpperCase().padStart(n, "0");
function flags(f) {
  return [["S", 0x80], ["Z", 0x40], ["A", 0x10], ["P", 0x04], ["C", 0x01]]
    .map(([n, bit]) => (f & bit ? n : "·")).join("");
}

function showState(s) {
  const rows = [
    [["A", hex(s.A, 2)], ["F", hex(s.F, 2) + " " + flags(s.F)]],
    [["B", hex(s.B, 2)], ["C", hex(s.C, 2)]],
    [["D", hex(s.D, 2)], ["E", hex(s.E, 2)]],
    [["H", hex(s.H, 2)], ["L", hex(s.L, 2)]],
    [["SP", hex(s.SP, 4)], ["PC", hex(s.PC, 4)]],
  ];
  const body = $("regs").tBodies[0];
  body.innerHTML = rows.map((pairs) => "<tr>" + pairs.map(([name, value]) => {
    const changed = prevState[name] !== undefined && prevState[name] !== s[name];
    return `<td class="name">${name}</td><td class="val${changed ? " changed" : ""}">${value}</td>`;
  }).join("") + "</tr>").join("");
  prevState = s;
  $("next").textContent = s.stopped ? "stopped (HLT with interrupts off)"
    : s.halted ? "HLT — waiting for an interrupt" : `${hex(s.PC, 4)}  ${s.next}`;
  const mhz = (s.hz / 1e6).toFixed(2);
  $("meter").textContent = `${mhz} MHz effective · ${Math.round(s.cycles).toLocaleString()} T-states · ` +
    `${s.instructions.toLocaleString()} instructions · 8080 time ${s.seconds.toFixed(1)} s · interrupts ${s.INTE ? "on" : "off"}`;
}

function setStatus(text) { $("status").textContent = text; }

// --- Worker -----------------------------------------------------------------------

worker.onmessage = (event) => {
  const msg = event.data;
  switch (msg.type) {
    case "status": setStatus(msg.text); $("overlay-text").textContent = msg.text; break;
    case "ready":
      glyphs = msg.glyphs; ready = true;
      $("overlay").classList.add("hidden");
      setStatus(`Running · loaded in ${msg.seconds.toFixed(1)} s · Python ${msg.python}`);
      document.body.dataset.ready = "1";
      canvas.focus();
      break;
    case "frame": video = msg.video; draw(); break;
    case "state": showState(msg.state); break;
    case "disk": {
      const url = URL.createObjectURL(new Blob([msg.bytes], { type: "application/octet-stream" }));
      const a = Object.assign(document.createElement("a"), { href: url, download: "disk.img" });
      document.body.append(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      break;
    }
    case "error": {
      const overlay = $("overlay");
      overlay.classList.remove("hidden"); overlay.classList.add("error");
      overlay.textContent = "Could not start the emulator.\n\n" + msg.text;
      setStatus("Error");
      break;
    }
  }
};

// --- Input ------------------------------------------------------------------------

canvas.addEventListener("keydown", (e) => {
  if (!ready || e.metaKey || e.altKey || e.isComposing) return;
  const known = NAMED_KEYS.has(e.key) || (e.key.length === 1 && e.key.charCodeAt(0) < 0x80);
  if (!known) return;
  if (e.ctrlKey && !/^[a-zA-Z@[\\\]^_]$/.test(e.key)) return;  // let Ctrl+1 etc. reach the browser
  if (e.ctrlKey && /^[cv]$/i.test(e.key) && window.getSelection().toString()) return;
  e.preventDefault();
  worker.postMessage({ type: "key", key: e.key, ctrl: e.ctrlKey });
});
canvas.addEventListener("paste", (e) => {
  const text = e.clipboardData.getData("text");
  if (text) { e.preventDefault(); worker.postMessage({ type: "type", text: text.replace(/\r\n?/g, "\n") }); }
});

let lastMouse = "";
function mouse(e) {
  if (!ready || !cell) return;
  const rect = canvas.getBoundingClientRect();
  const column = Math.min(COLUMNS - 1, Math.max(0, Math.floor((e.clientX - rect.left) / rect.width * COLUMNS)));
  const row = Math.min(ROWS - 1, Math.max(0, Math.floor((e.clientY - rect.top) / rect.height * ROWS)));
  const buttons = (e.buttons & 1 ? 1 : 0) | (e.buttons & 2 ? 2 : 0);
  const key = `${column},${row},${buttons}`;
  if (key === lastMouse) return;
  lastMouse = key;
  worker.postMessage({ type: "mouse", column, row, buttons });
}
canvas.addEventListener("mousemove", mouse);
canvas.addEventListener("mousedown", (e) => { canvas.focus(); e.preventDefault(); mouse(e); });
canvas.addEventListener("mouseup", mouse);
canvas.addEventListener("contextmenu", (e) => e.preventDefault());
canvas.addEventListener("touchstart", () => canvas.focus(), { passive: true });

$("typer").addEventListener("submit", (e) => {
  e.preventDefault();
  const input = $("typer-input");
  if (ready) worker.postMessage({ type: "type", text: input.value + "\n" });
  input.value = "";
});

// --- Controls -----------------------------------------------------------------------

$("speed").addEventListener("change", (e) => worker.postMessage({ type: "speed", speed: Number(e.target.value) }));
let paused = false;
$("pause").addEventListener("click", () => {
  paused = !paused;
  worker.postMessage({ type: "pause", paused });
  $("pause").textContent = paused ? "Run" : "Pause";
  setStatus(paused ? "Paused" : "Running");
});
$("reset").addEventListener("click", () => { worker.postMessage({ type: "reset" }); canvas.focus(); });
$("power").addEventListener("click", () => {
  if (confirm("Power off and on with a fresh starter disk? Files you saved will be lost.")) {
    worker.postMessage({ type: "power", freshDisk: true }); canvas.focus();
  }
});
$("download").addEventListener("click", () => worker.postMessage({ type: "disk" }));

// For automated tests (web/e2e.py) and the curious: the screen as text.
window.i8080 = {
  screenText() {
    if (!video || !glyphs) return "";
    const rows = [];
    for (let r = 0; r < ROWS; r++) {
      let line = "";
      for (let c = 0; c < COLUMNS; c++) line += glyphs[video[r * COLUMNS + c] & 0x7F];
      rows.push(line.replace(/\s+$/, ""));
    }
    return rows.join("\n");
  },
  get ready() { return ready; },
};

// --- Help and build info ----------------------------------------------------------

fetch("build.json").then((r) => r.json()).then((info) => {
  $("help").textContent = info.help.join("\n");
  const sha = (info.commit || "").slice(0, 7);
  $("build").innerHTML = `Built ${info.built} from <a href="https://github.com/alimed123/i8080-computer/commit/${info.commit}">${sha}</a>.`;
}).catch(() => {});

if (document.fonts && document.fonts.ready) document.fonts.ready.then(setupCanvas);
setupCanvas();
window.addEventListener("resize", () => { if (cell && (window.devicePixelRatio || 1) !== cell.dpr) setupCanvas(); });
