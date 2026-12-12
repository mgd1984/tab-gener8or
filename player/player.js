"use strict";
const $ = (id) => document.getElementById(id);
const audio = $("audio");
const names = "C C♯ D D♯ E F F♯ G G♯ A A♯ B".split(" ");
const nameOf = (pitch) => names[pitch % 12] + (Math.floor(pitch / 12) - 1);
const clock = (t) => Math.floor(t / 60) + ":" + String(Math.floor(t % 60)).padStart(2, "0");
const send = (type, data = {}) =>
  parent.postMessage({ isStreamlitMessage: true, type: "streamlit:" + type, ...data }, "*");
let args,
  notes = [],
  selected = 0,
  page = 0,
  cols = 16,
  synth = false,
  previewUrl,
  raf,
  lastHeight = 0;
const historyStack = [];
function resize() {
  const height = document.querySelector("main").offsetHeight;
  if (height && height !== lastHeight) {
    lastHeight = height;
    send("setFrameHeight", { height });
  }
}
new ResizeObserver(resize).observe(document.querySelector("main"));
function label(s) {
  const name = names[args.tuning[s] % 12];
  return s === 0 && name === "E" ? "e" : name;
}
function alternatives(pitch) {
  return args.tuning
    .map((open, string) => ({ string, fret: pitch - open }))
    .filter((p) => p.fret >= 0 && p.fret <= 22);
}
function make(tag, text, cls) {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = cls;
  return node;
}
function render() {
  cols = innerWidth <= 630 ? 8 : 16;
  page = Math.floor(selected / cols) * cols;
  const staff = $("staff");
  staff.replaceChildren();
  staff.style.setProperty("--cols", cols);
  args.tuning.forEach((open, s) => {
    const wire = make("span", "", "wire"),
      str = make("span", label(s), "label");
    wire.style.gridRow = str.style.gridRow = String(s + 1);
    wire.style.opacity = 0.6 + s * 0.075;
    str.style.gridColumn = "1";
    staff.append(str, wire);
  });
  notes.slice(page, page + cols).forEach((n, i) => {
    const b = make("button", n.fret, "note");
    b.setAttribute(
      "aria-label",
      "Note " +
        (page + i + 1) +
        ", " +
        nameOf(n.pitch) +
        ", string " +
        (n.string + 1) +
        ", fret " +
        n.fret,
    );
    b.style.gridArea = n.string + 1 + " / " + (i + 2);
    b.style.setProperty("--from", -n.string * 34 + 12 + "px");
    b.style.setProperty("--length", (args.tuning.length - 1) * 34 + "px");
    b.onclick = () => seekNote(page + i, true);
    staff.append(b);
  });
  $("count").textContent =
    (notes.length ? page + 1 : 0) +
    "–" +
    Math.min(notes.length, page + cols) +
    " / " +
    notes.length;
  $("prev").disabled = page === 0;
  $("next").disabled = page + cols >= notes.length;
  editPanel();
}
function editPanel() {
  const n = notes[selected];
  document
    .querySelectorAll(".note")
    .forEach((b, i) => b.setAttribute("aria-pressed", i + page === selected));
  $("pitch").textContent = n ? nameOf(n.pitch) : "—";
  $("alternates").replaceChildren();
  if (n)
    for (const p of alternatives(n.pitch)) {
      const b = make("button", label(p.string) + " " + p.fret, "");
      b.setAttribute("aria-label", "String " + (p.string + 1) + ", fret " + p.fret);
      b.setAttribute("aria-pressed", n.string === p.string);
      b.onclick = () => {
        if (n.string !== p.string) update(() => Object.assign(n, p));
      };
      $("alternates").append(b);
    }
  $("up").disabled = !n || !alternatives(n.pitch + 1).length;
  $("down").disabled = !n || !alternatives(n.pitch - 1).length;
  $("remove").disabled = !n;
  $("undo").disabled = historyStack.length === 0;
}
function choose(i) {
  if (i < 0 || i >= notes.length) return;
  selected = i;
  if (i < page || i >= page + cols) render();
  else editPanel();
}
// Synthesize the edited pitches on their original time axis. Both players
// share the same playback controls so A/B switching retains position.
function synthesize() {
  const sr = 22050,
    samples = Math.ceil(args.duration * sr);
  const buf = new ArrayBuffer(44 + 2 * samples),
    v = new DataView(buf);
  const text = (i, s) => [...s].forEach((c, j) => v.setUint8(i + j, c.charCodeAt(0)));
  const u32 = (i, value) => v.setUint32(i, value, true);
  const u16 = (i, value) => v.setUint16(i, value, true);
  text(0, "RIFF");
  u32(4, buf.byteLength - 8);
  text(8, "WAVEfmt ");
  u32(16, 16);
  u16(20, 1);
  u16(22, 1);
  u32(24, sr);
  u32(28, sr * 2);
  u16(32, 2);
  u16(34, 16);
  text(36, "data");
  u32(40, 2 * samples);
  for (const n of notes) {
    const freq = 440 * 2 ** ((n.pitch - 69) / 12);
    const first = Math.round(n.start * sr),
      last = Math.min(samples, Math.round(n.end * sr));
    for (let j = first; j < last; j++) {
      const t = (j - first) / sr,
        w = 2 * Math.PI * freq * t;
      const env = Math.min(1, t * 250, (last - j) / 330) * Math.exp(-2 * t);
      v.setInt16(
        44 + j * 2,
        Math.round(16000 * env * (Math.sin(w) + 0.45 * Math.sin(w * 2) + 0.16 * Math.sin(w * 3))),
        true,
      );
    }
  }
  return URL.createObjectURL(new Blob([buf], { type: "audio/wav" }));
}
function start() {
  audio.play().catch((e) => {
    if (e.name !== "AbortError")
      $("hint").textContent = "Playback unavailable. Try opening the app in its own tab.";
  });
}
function loadAudio(useSynth) {
  const time = audio.currentTime,
    playing = !audio.paused;
  audio.pause();
  synth = useSynth;
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = synth ? synthesize() : null;
  audio.src = previewUrl || "data:audio/wav;base64," + args.wav;
  audio.currentTime = time;
  audio.playbackRate = Number($("speed").value);
  $("synth").setAttribute("aria-pressed", synth);
  $("source").setAttribute("aria-pressed", !synth);
  if (playing) start();
}
function paint() {
  const t = audio.currentTime;
  $("seek").value = t;
  $("timeline").style.setProperty("--progress", (100 * t) / args.duration + "%");
  $("clock").textContent = clock(t) + " / " + clock(args.duration);
  if (!audio.paused && notes.length) {
    let i = notes.length - 1;
    while (i > 0 && notes[i].start > t + 0.008) i--;
    if (i !== selected) choose(i);
  }
}
function tick() {
  paint();
  if (!audio.paused) raf = requestAnimationFrame(tick);
}
function seekNote(i, play) {
  audio.pause();
  choose(i);
  audio.currentTime = notes[i].start;
  paint();
  if (play) start();
}
function update(change, undo = false) {
  audio.pause();
  if (!undo) {
    historyStack.push({ notes: notes.map((n) => ({ ...n })), selected });
    if (historyStack.length > 64) historyStack.shift();
  }
  change();
  selected = Math.max(0, Math.min(selected, notes.length - 1));
  if (synth) loadAudio(true);
  render();
  if (notes.length) seekNote(selected, false);
  send("setComponentValue", {
    value: notes.map((n) => [n.index, n.pitch, n.string]),
    dataType: "json",
  });
}
function transpose(step) {
  const n = notes[selected],
    pitch = n.pitch + step;
  const options = alternatives(pitch);
  update(() =>
    Object.assign(n, { pitch }, options.find((p) => p.string === n.string) || options[0]),
  );
}
$("source").onclick = () => loadAudio(false);
$("synth").onclick = () => loadAudio(true);
$("speed").onchange = () => {
  audio.playbackRate = Number($("speed").value);
};
$("seek").oninput = () => {
  audio.currentTime = Number($("seek").value);
  const next = notes.findIndex((n) => n.end > audio.currentTime);
  choose(next < 0 ? notes.length - 1 : next);
  paint();
};
$("prev").onclick = () => seekNote(page - cols, false);
$("next").onclick = () => seekNote(page + cols, false);
$("up").onclick = () => transpose(1);
$("down").onclick = () => transpose(-1);
$("remove").onclick = () => update(() => notes.splice(selected, 1));
$("undo").onclick = () =>
  update(() => {
    const state = historyStack.pop();
    notes = state.notes;
    selected = state.selected;
  }, true);
$("play").onclick = () => (audio.paused ? start() : audio.pause());
audio.onplay = () => {
  $("play").textContent = "Ⅱ";
  $("play").setAttribute("aria-label", "Pause");
  cancelAnimationFrame(raf);
  tick();
};
audio.onpause = () => {
  $("play").textContent = "▶";
  $("play").setAttribute("aria-label", "Play");
  cancelAnimationFrame(raf);
  paint();
};
window.addEventListener("resize", () => {
  if (args && (innerWidth <= 630 ? 8 : 16) !== cols) render();
});
window.addEventListener("message", (e) => {
  if (
    e.source !== parent ||
    e.data?.type !== "streamlit:render" ||
    args?.score_id === e.data.args.score_id
  )
    return;
  audio.pause();
  audio.currentTime = 0;
  selected = 0;
  historyStack.length = 0;
  args = e.data.args;
  document.documentElement.classList.toggle("folio", !!args.folio);
  notes = args.notes.map((n, index) => ({ ...n, index }));
  $("seek").max = args.duration;
  $("wave").setAttribute(
    "d",
    args.peaks
      .map((v, i) => "M" + (i * 2 + 1) + " " + (35 - 34 * v) + "v" + (68 * v + 0.4))
      .join(""),
  );
  $("source").textContent = args.folio ? "Original" : args.sample ? "Example" : "Recording";
  document.querySelector("main").hidden = false;
  loadAudio(false);
  render();
  paint();
  resize();
});
send("componentReady", { apiVersion: 1 });
