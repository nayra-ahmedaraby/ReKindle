// Several people in the frame at once (multi.html). Same model, threshold, quality gate and
// 3-of-5 vote as the single-person app (stream.js), applied to every face:
//   MultiFrameProcessor  every face in a frame -> observation (no pixels)
//   MultiFaceTracker     keeps each face's identity across frames (IoU), one vote window per face
//   MultiTrackDecider    per-face vote + one rule the single-person app doesn't need:
//                        a person can be only one face at a time. If two faces match the same
//                        person, only the stronger match keeps the name; the other is "unknown".
// No DOM here, so Node can test it (web/tests/multi.test.mjs).

import { alignFace } from "./align.js";
import * as Q from "./quality.js";
import { UNKNOWN, match } from "./matcher.js";
import { iou, DEFAULT_SMOOTH } from "./stream.js";

export const MAX_FACES = 4;

export class MultiFrameProcessor {
  constructor(detector, embedder, gate = Q.LIVE_GATE, maxFaces = MAX_FACES) {
    Object.assign(this, { detector, embedder, gate, maxFaces });
  }

  /** img: ImageData. -> {t, faces: [{box, landmarks, quality, emb}], ms}. The frame is not kept. */
  async process(img, t = 0) {
    const t0 = performance.now();
    const dets = this.detector.detectAll(img, this.maxFaces);
    const t1 = performance.now();
    const faces = [];
    let embedMs = 0;
    for (const d of dets) {
      const crop = alignFace(img.data, img.width, img.height, d.landmarks, 112);
      const quality = Q.assess(crop, d.box, d.landmarks, d.score);
      let emb = null;
      if (Q.check(quality, this.gate).length === 0) {
        const e0 = performance.now();
        emb = await this.embedder.embed(crop);
        embedMs += performance.now() - e0;
      }
      faces.push({ box: d.box, landmarks: d.landmarks, quality, emb });
    }
    const t2 = performance.now();
    return { t, faces, ms: { detect: t1 - t0, embed: embedMs, total: t2 - t0, faces: faces.length } };
  }
}

export class MultiFaceTracker {
  constructor(maxGap = 3, minIou = 0.3) {
    this.maxGap = maxGap; this.minIou = minIou;
    this.tracks = new Map();   // id -> {box, gap}
    this.next = 0;
  }

  /** boxes of this frame -> {ids (aligned with boxes), dropped (ids of tracks that ended)}. */
  update(boxes) {
    const pairs = [];
    for (const [id, tr] of this.tracks)
      boxes.forEach((b, j) => { const v = iou(b, tr.box); if (v >= this.minIou) pairs.push([v, id, j]); });
    pairs.sort((a, b) => b[0] - a[0]);
    const ids = new Array(boxes.length).fill(null), usedT = new Set();
    for (const [, id, j] of pairs) {
      if (usedT.has(id) || ids[j] !== null) continue;
      usedT.add(id); ids[j] = id;
    }
    const dropped = [];
    for (const [id, tr] of this.tracks) {
      if (usedT.has(id)) continue;
      tr.gap += 1;
      if (tr.gap > this.maxGap) { this.tracks.delete(id); dropped.push(id); }
    }
    boxes.forEach((b, j) => {
      if (ids[j] === null) ids[j] = this.next++;
      this.tracks.set(ids[j], { box: b, gap: 0 });
    });
    return { ids, dropped };
  }
}

/** Frame-level rule: one person per frame. entries: [{label, score} | null] -> same, duplicates made UNKNOWN. */
export function oneFacePerPerson(entries) {
  const best = new Map();
  entries.forEach((e, j) => {
    if (!e || e.label === UNKNOWN) return;
    if (!best.has(e.label) || e.score > entries[best.get(e.label)].score) best.set(e.label, j);
  });
  return entries.map((e, j) =>
    (!e || e.label === UNKNOWN || best.get(e.label) === j) ? e : { label: UNKNOWN, score: e.score, duplicate: true });
}

/** k-of-n vote over one face's window; same rule as TrackDecider in stream.js. */
export function vote(win, smooth, gallery) {
  const usable = win.filter((e) => e !== null);
  const counts = new Map();
  for (const e of usable) if (e.label !== UNKNOWN) {
    if (!counts.has(e.label)) counts.set(e.label, []);
    counts.get(e.label).push(e.score);
  }
  if (counts.size) {
    let bestLab = null, bestScores = [];
    for (const [lab, sc] of counts) if (sc.length > bestScores.length) { bestLab = lab; bestScores = sc; }
    if (bestScores.length >= smooth.minAgree) {
      const p = gallery.find((g) => g.id === bestLab);
      if (p) return { state: "known", label: bestLab, name: p.name, relationship: p.relationship,
                      confidence: bestScores.reduce((a, b) => a + b, 0) / bestScores.length };
    }
  }
  const best = usable.length ? Math.max(...usable.map((e) => e.score)) : 0;
  return { state: usable.length < smooth.minAgree ? "pending" : "unsure", label: null, name: null,
           relationship: null, confidence: best };
}

export class MultiTrackDecider {
  /** gallery: [{id, name, relationship, embeddings}], matchCfg: {tau, delta, topK} */
  constructor(gallery, matchCfg, smooth = DEFAULT_SMOOTH, gate = Q.LIVE_GATE) {
    Object.assign(this, { gallery, matchCfg, smooth, gate });
    this.reset();
  }
  reset() { this.tracker = new MultiFaceTracker(); this.windows = new Map(); }
  setGallery(g) { this.gallery = g; this.windows = new Map(); }

  /** obs: {faces: [{box, quality, emb}]} -> one decision per face, same order. */
  step(obs) {
    const faces = obs.faces || [];
    const { ids, dropped } = this.tracker.update(faces.map((f) => f.box));
    for (const id of dropped) this.windows.delete(id);

    const reasons = faces.map((f) => (f.quality ? Q.check(f.quality, this.gate) : ["no_quality"]));
    const raw = faces.map((f, j) => {
      if (reasons[j].length || !f.emb) return null;
      const r = match(f.emb, this.gallery, this.matchCfg);
      return { label: r.label, score: r.score };
    });
    const entries = oneFacePerPerson(raw);

    const out = faces.map((f, j) => {
      const id = ids[j];
      if (!this.windows.has(id)) this.windows.set(id, []);
      const win = this.windows.get(id);
      win.push(entries[j]);
      if (win.length > this.smooth.window) win.shift();
      return { ...vote(win, this.smooth, this.gallery), trackId: id, box: f.box,
               frameLabel: entries[j] ? entries[j].label : null, qualityReasons: reasons[j] };
    });

    // Track-level rule: if two faces' votes name the same person, the stronger keeps it.
    const keep = new Map();
    out.forEach((d, j) => {
      if (d.state !== "known") return;
      if (!keep.has(d.label) || d.confidence > out[keep.get(d.label)].confidence) keep.set(d.label, j);
    });
    return out.map((d, j) => (d.state === "known" && keep.get(d.label) !== j)
      ? { ...d, state: "unsure", label: null, name: null, relationship: null, conflict: true } : d);
  }
}

// "Mona, your daughter" in English; Arabic names and relations side by side (as in app.js)
const phrase = (d) => (!d.relationship ? d.name
  : /[\u0600-\u06FF]/.test(d.name + d.relationship) ? `${d.name} · ${d.relationship}` : `${d.name}, your ${d.relationship}`);

/** decisions (any order) -> {state, text}. Names left to right as the viewer sees them. */
export function bannerText(decisions, { mirrored = false } = {}) {
  if (!decisions.length) return { state: "no_face", text: "" };
  const cx = (d) => (d.box[0] + d.box[2]) / 2 * (mirrored ? -1 : 1);
  const known = decisions.filter((d) => d.state === "known").sort((a, b) => cx(a) - cx(b));
  const unsure = decisions.filter((d) => d.state === "unsure").length;
  if (known.length) {
    const extra = unsure ? ` · ${unsure === 1 ? "1 person" : `${unsure} people`} I'm not sure about` : "";
    return { state: "known", text: known.map(phrase).join(" · ") + extra };
  }
  if (unsure) return { state: "unsure", text: unsure === 1 ? "I'm not sure who this is"
                                                          : `I'm not sure who these ${unsure} people are` };
  return { state: "pending", text: "Looking…" };
}
