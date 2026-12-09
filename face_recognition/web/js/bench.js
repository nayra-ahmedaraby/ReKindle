// Per-frame latency of the whole browser pipeline (camera frame -> decision), per stage.
import { BlazeFace } from "./detector.js";
import { Embedder } from "./embedder.js";
import { FrameProcessor } from "./pipeline.js";
import { TrackDecider } from "./stream.js";
import { LOCKED } from "./locked.js";

const $ = (id) => document.getElementById(id);
const q = new URLSearchParams(location.search);

async function imageData(url) {
  const bmp = await createImageBitmap(await (await fetch(url)).blob());
  const c = new OffscreenCanvas(bmp.width, bmp.height), ctx = c.getContext("2d", { willReadFrequently: true });
  ctx.drawImage(bmp, 0, 0);
  return { c, ctx, img: ctx.getImageData(0, 0, c.width, c.height) };
}
const pct = (a, p) => { const s = [...a].sort((x, y) => x - y); return s[Math.min(s.length - 1, Math.floor(p * s.length))]; };

async function main() {
  const t0 = performance.now();
  const threads = q.has("threads") ? Number(q.get("threads")) : undefined;
  const [det, emb] = await Promise.all([BlazeFace.create({ delegate: q.get("delegate") || "CPU" }), Embedder.create({ threads })]);
  const loadMs = performance.now() - t0;
  const seq = await (await fetch("fixtures/seq.json")).json();
  const gallery = seq.gallery.map((p) => ({ ...p, embeddings: p.embeddings.map((e) => Float32Array.from(e)) }));
  const n = Number(q.get("n") || 40);
  const out = { userAgent: navigator.userAgent, cores: navigator.hardwareConcurrency, threads: emb.threads,
                crossOriginIsolated: self.crossOriginIsolated, model_load_ms: Math.round(loadMs), runs: {} };
  for (const [name, dir, count] of [["1280x720 (hard clip)", "seq_hard", 55], ["400x300 (clip)", "seq", 64]]) {
    const frames = [];
    for (let t = 0; t < Math.min(n, count); t++) frames.push(await imageData(`fixtures/${dir}/${String(t).padStart(3, "0")}.png`));
    const proc = new FrameProcessor(det, emb), dec = new TrackDecider(gallery, LOCKED);
    for (let w = 0; w < 3; w++) await proc.process(frames[w].img, 0);      // warm-up
    const rows = [];
    for (let i = 0; i < frames.length; i++) {
      $("status").textContent = `${name}: frame ${i + 1}/${frames.length}`;
      const f = frames[i];
      const a = performance.now();
      const img = f.ctx.getImageData(0, 0, f.c.width, f.c.height);   // what the app does per camera frame
      const grab = performance.now() - a;
      const o = await proc.process(img, i / 10);
      const b = performance.now();
      dec.step(o);
      const decide = performance.now() - b;
      rows.push({ grab, ...o.ms, decide, total: performance.now() - a });
    }
    out.runs[name] = Object.fromEntries(["grab", "detect", "align", "embed", "decide", "total"].map(
      (k) => [k, { p50: +pct(rows.map((r) => r[k]), 0.5).toFixed(1), p95: +pct(rows.map((r) => r[k]), 0.95).toFixed(1) }]));
  }
  $("summary").textContent = JSON.stringify(out, null, 2);
  $("status").textContent = "done";
  window.__bench = { done: true, summary: out };
}
main().catch((e) => { $("status").textContent = "ERROR " + e.message; window.__bench = { done: true, error: String(e) }; });
