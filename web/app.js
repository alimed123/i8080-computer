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

// Box-drawing and block characters are drawn as rectangles, not with the font: font
// glyphs rarely fill a whole cell (the rows here are 1.25 x the font size), so lines
// and frames would have gaps between rows. Drawn like this they join up seamlessly, the
// way the font ROM of a real text-mode display draws them.
// Each entry: single-line arms [up, right, down, left], or "double" corners/lines, or a
// block fill.
const LINES = {
  "─": [0, 1, 0, 1], "│": [1, 0, 1, 0], "┌": [0, 1, 1, 0], "┐": [0, 0, 1, 1], "└": [1, 1, 0, 0],
  "┘": [1, 0, 0, 1], "├": [1, 1, 1, 0], "┤": [1, 0, 1, 1], "┬": [0, 1, 1, 1], "┴": [1, 1, 0, 1],
  "┼": [1, 1, 1, 1],
};
const DOUBLE = { "═": "h", "║": "v", "╔": [1, 1], "╗": [-1, 1], "╚": [1, -1], "╝": [-1, -1] };
const BLOCKS = { "█": [0, 1, 1], "▀": [0, 0.5, 1], "▄": [0.5, 1, 1], "░": [0, 1, 0.25], "▒": [0, 1, 0.5], "▓": [0, 1, 0.75] };

// Snap to device pixels so neighbouring cells meet exactly, at any zoom.
const snap = (v) => Math.round(v * cell.dpr) / cell.dpr;
function rect(x0, y0, x1, y1) {
  const a = snap(x0), b = snap(y0);
  ctx.fillRect(a, b, Math.max(snap(x1) - a, 1 / cell.dpr), Math.max(snap(y1) - b, 1 / cell.dpr));
}

function drawGraphic(ch, x, y, w, h) {
  const t = Math.max(1, Math.round(h / 14));          // line thickness
  const cx = x + Math.floor(w / 2), cy = y + Math.floor(h / 2);
  const hline = (yy, x0, x1) => rect(Math.min(x0, x1), yy - t / 2, Math.max(x0, x1), yy + t / 2);
  const vline = (xx, y0, y1) => rect(xx - t / 2, Math.min(y0, y1), xx + t / 2, Math.max(y0, y1));
  const arms = LINES[ch];
  if (arms) {
    const [up, right, down, left] = arms;
    if (left || right) hline(cy, left ? x : cx - t / 2, right ? x + w : cx + t / 2);
    if (up || down) vline(cx, up ? y : cy - t / 2, down ? y + h : cy + t / 2);
    return true;
  }
  const double = DOUBLE[ch];
  if (double) {
    const g = Math.max(t + 1, Math.round(w / 5));    // half the gap between the two lines
    if (double === "h") { hline(cy - g, x, x + w); hline(cy + g, x, x + w); return true; }
    if (double === "v") { vline(cx - g, y, y + h); vline(cx + g, y, y + h); return true; }
    const [hd, vd] = double;                          // which way the arms go: right/left, down/up
    const edgeX = hd > 0 ? x + w : x, edgeY = vd > 0 ? y + h : y;
    // the outer line, then the inner one
    hline(cy - vd * g, cx - hd * (g + t / 2), edgeX); vline(cx - hd * g, cy - vd * (g + t / 2), edgeY);
    hline(cy + vd * g, cx + hd * (g - t / 2), edgeX); vline(cx + hd * g, cy + vd * (g - t / 2), edgeY);
    return true;
  }
  const block = BLOCKS[ch];
  if (block) {
    const [top, bottom, alpha] = block;
    ctx.globalAlpha = alpha;
    rect(x, y + h * top, x + w, y + h * bottom);
    ctx.globalAlpha = 1;
    return true;
  }
  return false;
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
        rect(x, y, x + w, y + h);
      }
      const ch = glyphs[byte & 0x7F];
      if (ch !== " ") {
        ctx.fillStyle = inverse ? BG : FG;
        if (!drawGraphic(ch, x, y, w, h)) ctx.fillText(ch, x, y + h / 2 + 1, w);
      }
    }
  }
}

// --- The CPU panel and the debugger ------------------------------------------------
// Everything shown here comes from web8080.WebMachine.debug() in the worker: the real
// Python CPU's registers, its disassembler and its memory. The page only draws it.

const hex = (v, n) => v.toString(16).toUpperCase().padStart(n, "0");
const esc = (text) => String(text).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const REGS = [["A", 2], ["B", 2], ["C", 2], ["D", 2], ["E", 2], ["H", 2], ["L", 2], ["SP", 4], ["PC", 4]];
const FLAGS = ["S", "Z", "AC", "P", "CY"];
let lastView = null, paused = false, pauseReason = "";
const STOP_TEXT = { breakpoint: "breakpoint", "step over": "stepped over", "step out": "stepped out", "run to cursor": "run to cursor" };
const WORKING_TEXT = { "step over": "stepping over…", "step out": "stepping out…", "run to cursor": "running to cursor…" };

let regEdit = null;       // the register being edited (its editor is open: do not redraw it)
let memEdit = null;       // the address of the memory byte being edited
let editNext = null;      // after a byte is written, edit this one

function showRegisters(s) {
  $("dbg-regs").innerHTML = REGS.map(([name, digits]) => {
    const changed = prevState[name] !== undefined && prevState[name] !== s[name];
    return `<span class="reg editable" data-reg="${name}" title="Click to change ${name}"><span class="n">${name}</span>` +
      `<span class="v${changed ? " changed" : ""}">${hex(s[name], digits)}</span></span>`;
  }).join("") +
    `<span class="reg flags" title="Flags (F = ${hex(s.F, 2)}H). Click one to flip it.">` +
    FLAGS.map((f) => `<button type="button" class="flag${s.flags[f] ? " on" : ""}" data-flag="${f}" aria-pressed="${!!s.flags[f]}" title="${f} = ${s.flags[f]}. Click to flip.">${f}</button>`).join("") + `</span>` +
    `<span class="reg stack" title="The top of the stack, from SP up"><span class="n">STACK</span><span class="v">${s.stack.map((w) => hex(w, 4)).join(" ")}</span></span>`;
}

function showState(s) {
  lastView = s;
  if (!regEdit) showRegisters(s);
  prevState = s;
  const where = (s.label ? ` (${s.label})` : "") + (s.program ? ` · ${s.program}` : "");
  $("next").textContent = s.stopped ? "stopped (HLT with interrupts off)"
    : s.halted ? "HLT — waiting for an interrupt" : `${hex(s.PC, 4)}  ${s.next}${where}`;
  const mhz = (s.hz / 1e6).toFixed(2);
  $("meter").textContent = `${mhz} MHz effective · ${Math.round(s.cycles).toLocaleString()} T-states · ` +
    `${s.instructions.toLocaleString()} instructions · 8080 time ${s.seconds.toFixed(1)} s · interrupts ${s.INTE ? "on" : "off"}`;
  showCode(s);
  showBreakpoints(s.breakpoints, s.breakpoint_labels);
  if (s.memory && !memEdit) { memory.start = s.memory_start; memory.bytes = s.memory; drawMemory(); }
  showDebugStatus();
}

function showCode(s) {
  const bps = new Set(s.breakpoints);
  $("code").innerHTML = s.code.map((line) => {
    const cls = [line.address === s.PC ? "pc" : "", bps.has(line.address) ? "bp" : "",
      line.address === s.PC && s.hit === s.PC ? "hit" : ""].filter(Boolean).join(" ");
    const lbl = line.label ? esc(line.label) + ":" : "";
    return `<li class="${cls}" data-address="${line.address}" title="${bps.has(line.address) ? "Clear" : "Set"} a breakpoint at ${hex(line.address, 4)}H">` +
      `<span class="gut">●</span><span class="addr">${hex(line.address, 4)}</span><span class="bytes">${line.bytes}</span>` +
      `<span class="lbl">${lbl}</span><span class="ins">${esc(line.text)}</span></li>`;
  }).join("");
}

function showBreakpoints(list, names) {
  $("bp-list").innerHTML = list.map((a, i) =>
    `<span class="chip" data-address="${a}">● ${hex(a, 4)}${names[i] ? " " + esc(names[i]) : ""}` +
    `<button type="button" aria-label="Remove the breakpoint at ${hex(a, 4)}H" title="Remove">×</button></span>`).join("") +
    (list.length > 1 ? `<span class="chip clear-all"><button type="button" title="Remove all breakpoints">clear all</button></span>` : "");
}

function showDebugStatus() {
  const pill = $("dbg-status"), s = lastView;
  pill.classList.toggle("paused", paused);
  pill.classList.toggle("hit", paused && pauseReason === "breakpoint");
  let text = "running";
  if (s && s.stopped) text = "stopped (HLT)";
  else if (paused && s) text = `${STOP_TEXT[pauseReason] || "paused"} · ${hex(s.PC, 4)}H${s.label ? " " + s.label : ""}`;
  else if (paused) text = "paused";
  else if (WORKING_TEXT[pauseReason]) text = WORKING_TEXT[pauseReason];
  pill.textContent = text;
  $("dbg-run").textContent = $("pause").textContent = paused ? "Run" : "Pause";
  $("dbg-step").disabled = $("dbg-over").disabled = $("dbg-out").disabled = !ready;
  document.body.dataset.paused = paused ? "1" : "0";
}

// The memory view: all 64 KB, 16 bytes a row, scrolled by the browser; only the rows in
// sight are drawn, and the worker is asked for just those bytes.
const MEM_ROWS = 0x10000 / 16;
const memory = { start: 0xE000, bytes: null, rowHeight: 20, first: -1 };
const memEl = $("mem");

function memoryRowsInSight() { return Math.ceil(memEl.clientHeight / memory.rowHeight) + 2; }

function requestMemory() {
  const first = Math.floor(memEl.scrollTop / memory.rowHeight);
  const rows = memoryRowsInSight();
  memory.first = first;
  if (ready) worker.postMessage({ type: "memory", start: first * 16, length: rows * 16 });
}

function drawMemory() {
  const s = lastView, bytes = memory.bytes;
  if (!bytes) return;
  const pcLen = s && s.code ? (s.code.find((l) => l.address === s.PC) || { size: 1 }).size : 1;
  const inRange = (a, from, n) => ((a - from) & 0xFFFF) < n;
  const bps = new Set(s ? s.breakpoints : []);
  const rows = Math.ceil(bytes.length / 16), html = [];
  for (let r = 0; r < rows; r++) {
    const base = (memory.start + r * 16) & 0xFFFF;
    let cells = "", text = "";
    for (let i = 0; i < 16; i++) {
      const a = (base + i) & 0xFFFF, v = bytes[r * 16 + i];
      if (v === undefined) break;
      const cls = ["b", v === 0 ? "z" : "", s && inRange(a, s.PC, pcLen) ? "pc" : "",
        s && inRange(a, s.SP, 2) ? "sp" : "", bps.has(a) ? "bp" : ""].filter(Boolean).join(" ");
      cells += `<span class="${cls}" data-address="${a}">${hex(v, 2)}</span>`;
      const c = v & 0x7F;
      text += c >= 0x20 && c < 0x7F ? esc(String.fromCharCode(c)) : "·";
    }
    html.push(`<div class="mem-row"><span class="a">${hex(base, 4)}</span>${cells}<span class="t">${text}</span></div>`);
  }
  const rowsEl = $("mem-rows");
  rowsEl.innerHTML = html.join("");
  rowsEl.style.transform = `translateY(${Math.floor(memory.start / 16) * memory.rowHeight}px)`;
  if (editNext !== null) { const next = editNext; editNext = null; startMemEdit(next); }
}

// --- Editing registers, flags and memory -------------------------------------------------
// Everything typed goes to the worker, which asks the Python CPU to change itself (and says
// no, with a message, to anything that is not a hex number of the right size).

let pendingEdit = null;   // { input, done(ok) } while a change is on its way to the worker

function showDebugMessage(text) {
  const el = $("dbg-msg");
  el.textContent = text;
  el.hidden = !text;
  clearTimeout(showDebugMessage.timer);
  if (text) showDebugMessage.timer = setTimeout(() => { el.hidden = true; }, 5000);
}

function sendEdit(message, input, done) {
  pendingEdit = { input, done };
  worker.postMessage(message);
}

function startEdit(container, className, value, maxLength, onCommit, onCancel) {
  const input = document.createElement("input");
  input.className = className;
  input.value = value;
  input.maxLength = maxLength + 3;   // room for a "0x" or "H"
  input.size = maxLength + 1;
  input.spellcheck = false;
  input.autocomplete = "off";
  input.setAttribute("aria-label", "New value, in hex. Enter saves, Esc cancels.");
  container.replaceChildren(input);
  input.focus(); input.select();
  let finished = false;
  const finish = (commit) => {
    if (finished) return;
    if (commit) onCommit(input, () => { finished = true; }); else { finished = true; onCancel(); }
  };
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); finish(true); }
    else if (e.key === "Escape") { e.preventDefault(); finish(false); }
    e.stopPropagation();
  });
  input.addEventListener("blur", () => setTimeout(() => finish(false), 120));
  return input;
}

function pauseForEdit() { if (!paused) setPaused(true); }

$("dbg-regs").addEventListener("click", (e) => {
  if (!ready) return;
  const flag = e.target.closest("[data-flag]");
  if (flag) {
    pauseForEdit();
    worker.postMessage({ type: "setFlag", name: flag.dataset.flag, on: !(lastView && lastView.flags[flag.dataset.flag]) });
    return;
  }
  const reg = e.target.closest(".reg[data-reg]");
  if (!reg || regEdit) return;
  pauseForEdit();
  const name = reg.dataset.reg, digits = name.length === 2 ? 4 : 2;
  regEdit = name;
  const close = () => { regEdit = null; if (lastView) showRegisters(lastView); };
  startEdit(reg.querySelector(".v"), "reg-input", hex(lastView[name], digits), digits,
    (input, lock) => sendEdit({ type: "setRegister", name, value: input.value }, input, (ok) => { if (ok) { lock(); close(); } }),
    close);
});

function startMemEdit(address) {
  const cell = memEl.querySelector(`.b[data-address="${address}"]`);
  if (!cell) return;
  memEdit = address;
  const close = () => { memEdit = null; drawMemory(); };
  const commit = (input, lock) => sendEdit({ type: "poke", address, value: input.value }, input, (ok) => {
    if (!ok) return;
    lock(); memEdit = null;
    editNext = (address + 1) & 0xFFFF;   // like a hex editor: on to the next byte (Esc stops)
  });
  startEdit(cell, "mem-input-cell", cell.textContent.trim(), 2, commit, close).dataset.address = address;
}
memEl.addEventListener("click", (e) => {
  const cell = e.target.closest(".b[data-address]");
  if (!cell || memEdit !== null || !ready) return;
  pauseForEdit();
  startMemEdit(Number(cell.dataset.address));
});

function scrollMemoryTo(address) {
  memEl.scrollTop = Math.max(0, Math.floor((address & 0xFFFF) / 16) - 2) * memory.rowHeight;
  requestMemory();
}

function setupMemory() {
  const probe = document.createElement("div");
  probe.className = "mem-row"; probe.textContent = "0";
  $("mem-rows").append(probe);
  memory.rowHeight = probe.getBoundingClientRect().height || 20;
  probe.remove();
  $("mem-spacer").style.height = `${MEM_ROWS * memory.rowHeight}px`;
  memEl.scrollTop = (0xE000 / 16) * memory.rowHeight;
}

function setPaused(value) {
  paused = value;
  worker.postMessage({ type: "pause", paused });
  showDebugStatus();
}

function badInput(input) {
  input.classList.add("bad");
  setTimeout(() => input.classList.remove("bad"), 1200);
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
      requestMemory();
      showDebugStatus();
      canvas.focus();
      break;
    case "paused":
      paused = msg.paused; pauseReason = msg.reason || "";
      setStatus(paused ? (pauseReason === "breakpoint" ? "Stopped at a breakpoint" : "Paused") : "Running");
      showDebugStatus();
      break;
    case "edit":
      if (pendingEdit) {
        const { input, done } = pendingEdit;
        pendingEdit = null;
        if (msg.ok) { showDebugMessage(""); input.classList.remove("bad"); done(true); }
        else { showDebugMessage(msg.error); input.classList.add("bad"); input.focus(); input.select(); done(false); }
      } else if (!msg.ok) showDebugMessage(msg.error);
      break;
    case "goto": $("mem-input").value = ""; scrollMemoryTo(msg.address); break;
    case "memory":
      memory.start = msg.start; memory.bytes = msg.bytes; drawMemory();
      break;
    case "badAddress": {
      const input = document.activeElement && document.activeElement.tagName === "INPUT" ? document.activeElement : $("bp-input");
      badInput(input);
      break;
    }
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

// The program buttons type a command at the prompt, as if typed on the keyboard.
$("programs").addEventListener("click", (e) => {
  const button = e.target.closest("button[data-run]");
  if (!button || !ready) return;
  worker.postMessage({ type: "type", text: button.dataset.run + "\n" });
  canvas.focus();
});

// --- Controls -----------------------------------------------------------------------

$("speed").addEventListener("change", (e) => worker.postMessage({ type: "speed", speed: Number(e.target.value) }));
$("pause").addEventListener("click", () => setPaused(!paused));
$("reset").addEventListener("click", () => { worker.postMessage({ type: "reset" }); canvas.focus(); });
$("power").addEventListener("click", () => {
  if (confirm("Power off and on with a fresh starter disk? Files you saved will be lost.")) {
    worker.postMessage({ type: "power", freshDisk: true }); canvas.focus();
  }
});
$("download").addEventListener("click", () => worker.postMessage({ type: "disk" }));

// --- Debugger controls --------------------------------------------------------------

$("dbg-run").addEventListener("click", () => setPaused(!paused));
$("dbg-step").addEventListener("click", () => worker.postMessage({ type: "step" }));
$("dbg-over").addEventListener("click", () => worker.postMessage({ type: "stepOver" }));
$("dbg-out").addEventListener("click", () => worker.postMessage({ type: "stepOut" }));
$("dbg-reset").addEventListener("click", () => worker.postMessage({ type: "reset" }));
// A click on a code line sets or clears a breakpoint; Alt-, Shift- or Ctrl-click (or the
// right-click menu) runs the CPU to that line.
$("code").addEventListener("click", (e) => {
  const li = e.target.closest("li[data-address]");
  if (!li) return;
  const address = Number(li.dataset.address);
  if (e.altKey || e.shiftKey || e.ctrlKey || e.metaKey) worker.postMessage({ type: "runTo", address });
  else worker.postMessage({ type: "breakpoint", address });
});
const menu = $("menu");
let menuAddress = 0;
function closeMenu() { menu.hidden = true; }
$("code").addEventListener("contextmenu", (e) => {
  const li = e.target.closest("li[data-address]");
  if (!li) return;
  e.preventDefault();
  menuAddress = Number(li.dataset.address);
  menu.hidden = false;
  menu.style.left = Math.min(e.clientX, window.innerWidth - menu.offsetWidth - 8) + "px";
  menu.style.top = Math.min(e.clientY, window.innerHeight - menu.offsetHeight - 8) + "px";
  menu.firstElementChild.focus();
});
menu.querySelectorAll("li").forEach((item) => item.setAttribute("tabindex", "-1"));
menu.addEventListener("click", (e) => {
  const action = e.target.closest("li")?.dataset.action;
  closeMenu();
  if (action === "run-to") worker.postMessage({ type: "runTo", address: menuAddress });
  else if (action === "breakpoint") worker.postMessage({ type: "breakpoint", address: menuAddress });
  else if (action === "memory") scrollMemoryTo(menuAddress);
});
menu.addEventListener("keydown", (e) => {
  const items = [...menu.children], i = items.indexOf(document.activeElement);
  if (e.key === "ArrowDown") items[(i + 1) % items.length].focus();
  else if (e.key === "ArrowUp") items[(i + items.length - 1) % items.length].focus();
  else if (e.key === "Enter") document.activeElement.click();
  else if (e.key === "Escape") closeMenu();
  else return;
  e.preventDefault();
});
document.addEventListener("pointerdown", (e) => { if (!menu.contains(e.target)) closeMenu(); });
window.addEventListener("scroll", closeMenu, true);
$("bp-list").addEventListener("click", (e) => {
  if (!e.target.closest("button")) return;
  const chip = e.target.closest(".chip");
  if (chip.classList.contains("clear-all")) worker.postMessage({ type: "clearBreakpoints" });
  else worker.postMessage({ type: "breakpoint", address: Number(chip.dataset.address), set: false });
});
$("bp-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const input = $("bp-input"), text = input.value.trim();
  if (!text) return;
  worker.postMessage({ type: "breakpoint", address: text, set: true });
  input.value = "";
});
$("mem-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const text = $("mem-input").value.trim();
  if (text) worker.postMessage({ type: "goto", text });
});
document.querySelectorAll("[data-goto]").forEach((button) => button.addEventListener("click", () => {
  const where = button.dataset.goto, s = lastView;
  if (where === "PC" || where === "SP") { if (s) scrollMemoryTo(s[where]); }
  else if (where === "HL") { if (s) scrollMemoryTo((s.H << 8) | s.L); }
  else scrollMemoryTo(parseInt(where, 16));
}));
let memTimer = 0;
memEl.addEventListener("scroll", () => { clearTimeout(memTimer); memTimer = setTimeout(() => requestMemory(), 30); });
window.addEventListener("resize", () => requestMemory());
document.addEventListener("keydown", (e) => {
  if (!ready || e.ctrlKey || e.metaKey || e.altKey) return;
  const action = { F8: () => setPaused(!paused), F10: () => worker.postMessage({ type: "stepOver" }),
                   F11: () => worker.postMessage({ type: e.shiftKey ? "stepOut" : "step" }) }[e.key];
  if (action) { e.preventDefault(); action(); }
});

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
  get debug() { return lastView; },   // the debugger's last view (registers, code...)
  get paused() { return paused; },
};

// --- Help and build info ----------------------------------------------------------

fetch("build.json").then((r) => r.json()).then((info) => {
  $("help").textContent = info.help.join("\n");
  const sha = (info.commit || "").slice(0, 7);
  $("build").innerHTML = `Built ${info.built} from <a href="https://github.com/alimed123/i8080-computer/commit/${info.commit}">${sha}</a>.`;
}).catch(() => {});

if (document.fonts && document.fonts.ready) document.fonts.ready.then(setupCanvas);
setupCanvas();
setupMemory();
window.addEventListener("resize", () => { if (cell && (window.devicePixelRatio || 1) !== cell.dpr) setupCanvas(); });
