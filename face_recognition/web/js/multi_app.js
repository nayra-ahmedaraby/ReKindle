// Rekindle web app, several people at once (multi.html). Same model, threshold, quality gate and
// 3-of-5 vote as app.js, applied to every face in the frame (up to MAX_FACES), plus the rule that
// one person can be only one face at a time (multi.js). Same privacy rules as app.js: frames live
// only for the current step; only consenting, enrolled people's embeddings + one thumbnail are kept
// (the same IndexedDB gallery, so people enrolled in either page are recognised in both).

import { BlazeFace, hasWebGL, WEBGL_HELP } from "./detector.js";
import { Embedder } from "./embedder.js";
import { FrameProcessor } from "./pipeline.js";
import { MultiFrameProcessor, MultiTrackDecider, bannerText, MAX_FACES } from "./multi.js";
import { selectFromObservations, usable, EnrollmentError, ENROLL_CFG } from "./enroll.js";
import * as Q from "./quality.js";
import * as G from "./gallery.js";
import { LOCKED } from "./locked.js";
import { findDuplicate } from "./matcher.js";
import * as S from "./sync.js";

const $ = (id) => document.getElementById(id);
const FPS = 10;
const ENROLL_SCRIPT = [[0, "Look straight at the camera"], [2.5, "Slowly turn your head to your left"],
  [4.5, "Slowly turn your head to your right"], [6.5, "Tilt your head slightly up"],
  [8.0, "Tilt your head slightly down"], [9.5, "Back to the centre"]];
const ENROLL_SECONDS = 11;
const HINTS = { small: "Come a little closer", blurry: "Hold still", dark: "More light, please",
  bright: "Too bright: turn away from the light", yaw: "Turn back towards the camera a little",
  pitch: "Level your head a little", roll: "Straighten your head", low_conf: "Face the camera",
  others: "Only the person being added should be in view" };

const state = {
  detector: null, embedder: null, live: null, decider: null, profiles: [],
  stream: null, facing: "user", running: false, enrolling: false, timer: null,
  canvas: null, ctx: null, ms: [],
};
// Test/diagnostic hook: counters and the last decisions only (no pixels, no embeddings).
const stats = { ready: false, frames: 0, faces: {}, states: { no_face: 0, pending: 0, unsure: 0, known: 0 },
                named: {}, maxNamedTogether: 0, conflicts: 0, last: null };
window.__rekindle = stats;

function setStatus(s) { $("status").textContent = s; }

async function init() {
  try {
    if (!hasWebGL()) {
      throw new Error(WEBGL_HELP);
    }
    setStatus("Loading face models (on this device)…");
    [state.detector, state.embedder] = await Promise.all([BlazeFace.create(), Embedder.create()]);
    if (state.embedder.modelVersion !== LOCKED.modelVersion) throw new Error("model / threshold mismatch");
    state.live = new MultiFrameProcessor(state.detector, state.embedder, Q.LIVE_GATE, MAX_FACES);
    // With the Rekindle backend behind this page, the caregiver's list is the gallery (sync.js).
    // Served alone (python web/serve.py) the page stays standalone and never calls anything.
    state.managed = await S.start(LOCKED.modelVersion, reloadProfiles);
    applyMode();
    await reloadProfiles();
    state.decider = new MultiTrackDecider(compatible(), LOCKED);
    setStatus(`Ready · ${LOCKED.modelVersion} · threshold ${LOCKED.tau} · up to ${MAX_FACES} faces · ` +
              `${state.embedder.threads} thread(s)`);
    $("btnCamera").disabled = false;
    $("btnEnroll").disabled = false;
    stats.ready = true;
    if (new URLSearchParams(location.search).has("autostart")) await startCamera();
  } catch (e) {
    setStatus("Could not start: " + e.message);
    console.error(e);
  }
}

const compatible = () => state.profiles.filter((p) => p.compatible);

/** Managed mode: people are added and removed by the caregiver, not on this device (as in app.js). */
function applyMode() {
  if (!state.managed) return;
  for (const id of ["enrollTitle", "enrollForm", "btnWipe"]) $(id).hidden = true;
  $("noPeople").textContent = "Nobody is registered yet. The caregiver adds people and sends them a link.";
  $("privacyText").textContent = "Camera frames are processed on this device and discarded immediately. " +
    "No picture or video is uploaded. This device only downloads the list of registered people from its own server.";
}

async function reloadProfiles() {
  state.profiles = await G.loadProfiles(LOCKED.modelVersion);
  if (state.decider) state.decider.setGallery(compatible());
  const ul = $("people");
  ul.replaceChildren();
  for (const p of state.profiles) {
    const li = document.createElement("li");
    li.append(thumbCanvas(p.thumbnail));
    const who = document.createElement("span");
    who.className = "who";
    who.append(p.name, document.createElement("br"));
    const small = document.createElement("small");
    small.textContent = p.compatible ? (p.relationship || "") : "made with another model: please record again";
    if (!p.compatible) small.className = "stale";
    who.append(small);
    const del = document.createElement("button");
    del.textContent = "Delete";
    del.className = "danger";
    del.onclick = async () => {
      if (!confirm(`Delete ${p.name}? Their face data and picture are removed from this device.`)) return;
      await G.deleteProfile(p.id);
      await reloadProfiles();
    };
    li.append(who);
    if (!state.managed) li.append(del);
    ul.append(li);
  }
  $("noPeople").hidden = state.profiles.length > 0;
}

function thumbCanvas(rgb) {
  const c = document.createElement("canvas");
  c.width = c.height = 112;
  if (rgb) {
    const img = new ImageData(112, 112);
    for (let i = 0, j = 0; j < rgb.length; i += 4, j += 3) {
      img.data[i] = rgb[j]; img.data[i + 1] = rgb[j + 1]; img.data[i + 2] = rgb[j + 2]; img.data[i + 3] = 255;
    }
    c.getContext("2d").putImageData(img, 0, 0);
  }
  return c;
}

// ------------------------------------------------------------------ camera
async function startCamera() {
  stopCamera();
  state.stream = await navigator.mediaDevices.getUserMedia({
    audio: false, video: { facingMode: state.facing, width: { ideal: 1280 }, height: { ideal: 720 } },
  });
  const v = $("video");
  v.srcObject = state.stream;
  await v.play();
  v.classList.toggle("mirror", state.facing === "user");
  state.canvas = new OffscreenCanvas(v.videoWidth, v.videoHeight);
  state.ctx = state.canvas.getContext("2d", { willReadFrequently: true });
  const ov = $("overlay");
  ov.width = v.videoWidth; ov.height = v.videoHeight;
  $("btnCamera").textContent = "Stop camera";
  $("btnFlip").disabled = false;
  state.decider.reset();
  state.running = true;
  loop();
}

function stopCamera() {
  state.running = false;
  clearTimeout(state.timer);
  if (state.stream) state.stream.getTracks().forEach((t) => t.stop());
  state.stream = null;
  $("video").srcObject = null;
  $("btnCamera").textContent = "Start camera";
  $("btnFlip").disabled = true;
  if (state.ctx) state.ctx.clearRect(0, 0, state.canvas.width, state.canvas.height);   // drop the last frame
  clearOverlay();
  showBanner({ state: "idle", text: "Camera is off" });
}

/** The current camera frame as ImageData. It is overwritten by the next call. */
function grabFrame() {
  const v = $("video");
  if (state.canvas.width !== v.videoWidth || state.canvas.height !== v.videoHeight) {
    state.canvas.width = v.videoWidth; state.canvas.height = v.videoHeight;
  }
  state.ctx.drawImage(v, 0, 0);
  return state.ctx.getImageData(0, 0, state.canvas.width, state.canvas.height);
}

async function loop() {
  if (!state.running) return;
  const t0 = performance.now();
  if (!state.enrolling && $("video").readyState >= 2) {
    const obs = await state.live.process(grabFrame(), t0 / 1000);
    const ds = state.decider.step(obs);
    const b = bannerText(ds, { mirrored: state.facing === "user" });
    record(ds, b, performance.now() - t0, obs.ms);
    drawOverlay(ds);
    showBanner(b);
  }
  const wait = Math.max(0, 1000 / FPS - (performance.now() - t0));
  state.timer = setTimeout(loop, wait);
}

function record(ds, b, total, ms) {
  stats.frames += 1;
  stats.faces[ds.length] = (stats.faces[ds.length] || 0) + 1;
  stats.states[b.state] += 1;
  const names = ds.filter((d) => d.state === "known").map((d) => d.label);
  for (const l of names) stats.named[l] = (stats.named[l] || 0) + 1;
  stats.maxNamedTogether = Math.max(stats.maxNamedTogether, names.length);
  stats.conflicts += ds.filter((d) => d.conflict).length;
  stats.last = { state: b.state, faces: ds.length, labels: names };
  state.ms.push({ total, ...ms });
  if (state.ms.length > 100) state.ms.shift();
  if (stats.frames % 10 === 0) {
    const med = (k) => { const a = state.ms.map((m) => m[k]).sort((x, y) => x - y); return a[a.length >> 1]; };
    stats.latency = { total: med("total"), detect: med("detect"), embed: med("embed") };
    const fps = Math.min(FPS, 1000 / med("total"));
    $("perf").textContent = `frame ${med("total").toFixed(0)} ms (detect ${med("detect").toFixed(0)}, ` +
      `embed ${med("embed").toFixed(0)} for ${ds.length} face${ds.length === 1 ? "" : "s"}) · ${fps.toFixed(0)} fps`;
  }
}

function showBanner(b) {
  $("banner").dataset.state = b.state;
  $("bannerText").textContent = b.text;
}

function clearOverlay() {
  const ov = $("overlay");
  ov.getContext("2d").clearRect(0, 0, ov.width, ov.height);
}

function drawOverlay(ds) {
  const ov = $("overlay"), ctx = ov.getContext("2d");
  ctx.clearRect(0, 0, ov.width, ov.height);
  ctx.lineWidth = Math.max(3, ov.width / 300);
  const fs = Math.round(ov.width / 40);
  ctx.font = `600 ${fs}px system-ui, sans-serif`;
  for (const d of ds) {
    let [x0, y0, x1, y1] = d.box;
    if (state.facing === "user") [x0, x1] = [ov.width - x1, ov.width - x0];    // video is mirrored
    // green = recognised, amber = checked and not anyone enrolled (same colour as the banner), grey = still deciding (first frames)
    const known = d.state === "known", unknown = d.state === "unsure";
    const color = known ? "#1f9d55" : unknown ? "#c98a12" : "#8a939b";
    ctx.strokeStyle = color;
    ctx.strokeRect(x0, y0, x1 - x0, y1 - y0);
    const label = known ? (d.relationship ? `${d.name} · ${d.relationship}` : d.name)
                        : unknown ? "Not sure" : "";
    if (!label) continue;
    const w = ctx.measureText(label).width + 16, h = fs + 14;
    ctx.fillStyle = color;
    ctx.fillRect(x0, Math.max(0, y0 - h), w, h);
    ctx.fillStyle = "#fff";
    ctx.fillText(label, x0 + 8, Math.max(0, y0 - h) + h - 10);
  }
}

// ------------------------------------------------------------------ enrollment
// One person at a time: a frame with more than one face is not used, so nobody else's face can
// end up in the new profile.
async function enroll(ev) {
  ev.preventDefault();
  const name = $("fName").value.trim(), rel = $("fRel").value.trim();
  if (state.managed || !name || !$("fConsent").checked) return;
  if (!state.running) await startCamera();
  state.enrolling = true;
  $("btnEnroll").disabled = true;
  $("enrollMsg").textContent = "";
  clearOverlay();
  showBanner({ state: "pending", text: "Recording…" });
  const proc = new FrameProcessor(state.detector, state.embedder, ENROLL_CFG.gate, { keepCrop: true });
  const obs = [];
  let crowded = 0;
  $("guide").hidden = false;
  const t0 = performance.now();
  try {
    let t;
    while ((t = (performance.now() - t0) / 1000) < ENROLL_SECONDS) {
      $("prompt").textContent = ENROLL_SCRIPT.filter(([s]) => t >= s).pop()[1];
      const f0 = performance.now();
      const frame = grabFrame();
      const others = state.detector.detectAll(frame, 2).length > 1;
      const o = await proc.process(frame, t);
      if (others) { o.emb = null; crowded += 1; }        // never use a frame with someone else in it
      const ok = usable(o);
      if (!ok) o.crop = null;                            // keep crops only of usable frames (thumbnail pool)
      obs.push(o);
      $("ring").classList.toggle("ok", ok);
      const reasons = others ? ["others"] : o.quality ? Q.check(o.quality, ENROLL_CFG.gate) : ["no_face"];
      $("hint").textContent = ok ? "Good" : (HINTS[reasons[0]] || "Look at the camera");
      await sleep(Math.max(0, 1000 / FPS - (performance.now() - f0)));
    }
    if (crowded > obs.length / 2)
      throw new EnrollmentError("Someone else was in view for most of the recording. " +
                                "Please record again with only the person being added in view.");
    const { embeddings, thumbIndex, report } = selectFromObservations(obs);
    // The same person twice would never be named again (two equal scores fail the margin rule):
    // a new recording of someone already here replaces the old one (as in app.js).
    const dup = findDuplicate(embeddings, compatible(), LOCKED);
    const old = dup && state.profiles.find((p) => p.id === dup.id);
    if (old && !confirm(`This looks like ${old.name}, who is already added. ` +
                        `Replace ${old.name}'s recording with this one?`))
      throw new EnrollmentError(`Not saved: this person is already added as ${old.name}.`);
    await G.saveProfile({ id: old ? old.id : crypto.randomUUID(), name, relationship: rel, embeddings,
                          modelVersion: state.embedder.modelVersion, thumbnail: obs[thumbIndex].crop });
    $("enrollMsg").textContent = old
      ? `${name}: recording replaced (${report.selected} views kept from ${report.frames} frames).`
      : `${name} added (${report.selected} views kept from ${report.frames} frames).`;
    $("enrollForm").reset();
    await reloadProfiles();
  } catch (e) {
    $("enrollMsg").textContent = e instanceof EnrollmentError ? e.message : "Something went wrong: " + e.message;
    if (!(e instanceof EnrollmentError)) console.error(e);
  } finally {
    for (const o of obs) { o.crop = null; o.emb = null; }   // every other frame's data is dropped here
    obs.length = 0;
    $("guide").hidden = true;
    state.enrolling = false;
    state.decider.reset();
    $("btnEnroll").disabled = false;
  }
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

$("btnCamera").onclick = () => (state.running ? stopCamera() : startCamera().catch((e) => setStatus("Camera: " + e.message)));
$("btnFlip").onclick = () => { state.facing = state.facing === "user" ? "environment" : "user"; startCamera(); };
$("enrollForm").addEventListener("submit", enroll);
$("btnWipe").onclick = async () => {
  if (!confirm("Delete everyone's face data and pictures from this device?")) return;
  await G.deleteAll();
  await reloadProfiles();
};
document.addEventListener("visibilitychange", () => { if (document.hidden && state.running) stopCamera(); });

$("btnCamera").disabled = true;
init();
