// Browser-vs-Python parity on web/fixtures (see web/tools/make_fixtures.py). Results go to the
// page and to window.__parity for the automated test (web/tests/test_web.py).
import { BlazeFace } from "./detector.js";
import { Embedder } from "./embedder.js";
import { alignFace } from "./align.js";
import { FrameProcessor } from "./pipeline.js";
import { TrackDecider } from "./stream.js";
import { dot } from "./matcher.js";
import * as Q from "./quality.js";

const $ = (id) => document.getElementById(id);
const status = (s) => { $("status").textContent = s; };

async function loadImageData(url) {
  const blob = await (await fetch(url)).blob();
  const bmp = await createImageBitmap(blob, { colorSpaceConversion: "none", premultiplyAlpha: "none" });
  const c = new OffscreenCanvas(bmp.width, bmp.height);
  const ctx = c.getContext("2d", { willReadFrequently: true });
  ctx.drawImage(bmp, 0, 0);
  bmp.close();
  return ctx.getImageData(0, 0, c.width, c.height);
}
const rgbOf = (img) => {
  const out = new Uint8Array(img.width * img.height * 3);
  for (let i = 0, j = 0; i < img.data.length; i += 4, j += 3) { out[j] = img.data[i]; out[j + 1] = img.data[i + 1]; out[j + 2] = img.data[i + 2]; }
  return out;
};
const stats = (a) => {
  const s = [...a].sort((x, y) => x - y);
  const q = (p) => s[Math.min(s.length - 1, Math.floor(p * (s.length - 1)))];
  return { n: s.length, min: s[0], p05: q(0.05), median: q(0.5), max: s[s.length - 1] };
};

async function main() {
  const delegate = new URLSearchParams(location.search).get("delegate") || "CPU";
  status("loading models…");
  const [det, emb] = await Promise.all([BlazeFace.create({ delegate }), Embedder.create()]);
  const fx = await (await fetch("fixtures/images.json")).json();
  const rows = [];
  for (const r of fx.images) {
    status(`image ${r.name}`);
    const img = await loadImageData(`fixtures/images/${r.name}.png`);
    const refCrop = rgbOf(await loadImageData(`fixtures/crops/${r.name}.png`));
    const ref = Float32Array.from(r.embedding);
    // A. model only: Python's crop through the browser model
    const cosModel = dot(await emb.embed(refCrop), ref);
    // B. warp only: Python's landmarks through the browser alignment
    const crop = alignFace(img.data, img.width, img.height, r.landmarks, 112);
    let maxDiff = 0, sumDiff = 0;
    for (let i = 0; i < crop.length; i++) { const d = Math.abs(crop[i] - refCrop[i]); maxDiff = Math.max(maxDiff, d); sumDiff += d; }
    // C + D. browser detector, then the whole browser pipeline
    const d = det.detect(img);
    let lmErr = null, scoreDiff = null, cosE2E = null, qual = null;
    if (d) {
      lmErr = Math.max(...d.landmarks.map(([x, y], k) => Math.hypot(x - r.landmarks[k][0], y - r.landmarks[k][1])));
      scoreDiff = Math.abs(d.score - r.score);
      const c2 = alignFace(img.data, img.width, img.height, d.landmarks, 112);
      cosE2E = dot(await emb.embed(c2), ref);
      const q = Q.assess(c2, d.box, d.landmarks, d.score);
      qual = { sharpRel: Math.abs(q.sharpness - r.quality.sharpness) / Math.max(r.quality.sharpness, 1),
               bright: Math.abs(q.brightness - r.quality.brightness),
               gateSame: Q.check(q, Q.LIVE_GATE).join() === Q.check(r.quality, Q.LIVE_GATE).join() };
    }
    rows.push({ name: r.name, condition: r.condition, cosModel, warpMax: maxDiff, warpMean: sumDiff / crop.length,
                detected: !!d, lmErr, scoreDiff, cosE2E, ...qual });
  }

  // E. decisions on clips: browser pipeline + decider vs the Python Recognizer, frame by frame
  const seqRows = [];
  for (const clip of ["seq", "seq_hard"]) {
    const seq = await (await fetch(`fixtures/${clip}.json`)).json();
    const gallery = seq.gallery.map((p) => ({ ...p, embeddings: p.embeddings.map((e) => Float32Array.from(e)) }));
    const proc = new FrameProcessor(det, emb);
    const dec = new TrackDecider(gallery, seq.match);
    for (let t = 0; t < seq.frames; t++) {
      status(`${clip} frame ${t + 1}/${seq.frames}`);
      const img = await loadImageData(`fixtures/${clip}/${String(t).padStart(3, "0")}.png`);
      const dcs = dec.step(await proc.process(img, t / 10));
      const p = seq.decisions[t];
      seqRows.push({ clip, t, truth: seq.truth[t], py: `${p.state}:${p.label ?? ""}`, js: `${dcs.state}:${dcs.label ?? ""}`,
                     pyFrame: p.frame_label, jsFrame: dcs.frameLabel });
    }
  }

  const ok = rows.filter((r) => r.detected);
  const summary = {
    images: rows.length,
    cos_model: stats(rows.map((r) => r.cosModel)),
    warp_max_abs_diff: stats(rows.map((r) => r.warpMax)),
    warp_mean_abs_diff: stats(rows.map((r) => r.warpMean)),
    detected: ok.length,
    landmark_err_px: stats(ok.map((r) => r.lmErr)),
    det_score_diff: stats(ok.map((r) => r.scoreDiff)),
    cos_end_to_end: stats(ok.map((r) => r.cosE2E)),
    cos_end_to_end_by_condition: Object.fromEntries([...new Set(ok.map((r) => r.condition))].map(
      (c) => [c, stats(ok.filter((r) => r.condition === c).map((r) => r.cosE2E)).min])),
    gate_agreement: ok.filter((r) => r.gateSame).length / Math.max(ok.length, 1),
    sharpness_rel_diff_max: Math.max(...ok.map((r) => r.sharpRel)),
    clip_frames: seqRows.length,
    clip_decision_agreement: seqRows.filter((r) => r.py === r.js).length / seqRows.length,
    clip_frame_label_agreement: seqRows.filter((r) => r.pyFrame === r.jsFrame).length / seqRows.length,
    clip_disagreements: seqRows.filter((r) => r.py !== r.js),
    clip_wrong_names_js: seqRows.filter((r) => r.js.startsWith("known:") && r.js.slice(6) !== r.truth).length,
    clip_wrong_names_py: seqRows.filter((r) => r.py.startsWith("known:") && r.py.slice(6) !== r.truth).length,
    clip_named_js: seqRows.filter((r) => r.js.startsWith("known:")).length,
    clip_named_py: seqRows.filter((r) => r.py.startsWith("known:")).length,
    clip_frame_label_disagreements: seqRows.filter((r) => r.pyFrame !== r.jsFrame),
    delegate, threads: emb.threads, crossOriginIsolated: self.crossOriginIsolated,
  };
  $("summary").textContent = JSON.stringify(summary, null, 2);
  status("done");
  window.__parity = { done: true, summary, rows, seqRows };
}

main().catch((e) => { status("ERROR " + e.message); window.__parity = { done: true, error: String(e.stack || e) }; });
