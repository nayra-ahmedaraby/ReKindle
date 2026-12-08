// Per-track decisions: primary-face tracker + k-of-n vote. Port of rekindle_face/stream.py
// (TrackDecider, "vote" mode). An observation is {t, box|null, quality|null, emb|null}: no pixels.

import * as Q from "./quality.js";
import { UNKNOWN, match } from "./matcher.js";

export function iou(a, b) {
  const x0 = Math.max(a[0], b[0]), y0 = Math.max(a[1], b[1]);
  const x1 = Math.min(a[2], b[2]), y1 = Math.min(a[3], b[3]);
  const inter = Math.max(0, x1 - x0) * Math.max(0, y1 - y0);
  const union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter;
  return union > 0 ? inter / union : 0;
}

export class PrimaryFaceTracker {
  constructor(maxGap = 3, minIou = 0.3) {
    this.maxGap = maxGap; this.minIou = minIou;
    this.id = null; this.last = null; this.gap = 0; this.next = 0;
  }
  update(box) {
    if (!box) {
      this.gap += 1;
      if (this.gap > this.maxGap) { this.id = null; this.last = null; }
      return null;
    }
    if (this.id === null || iou(box, this.last) < this.minIou) { this.id = this.next; this.next += 1; }
    this.last = box; this.gap = 0;
    return this.id;
  }
}

export const DEFAULT_SMOOTH = Object.freeze({ window: 5, minAgree: 3 });

export class TrackDecider {
  /** gallery: [{id, name, relationship, embeddings}], matchCfg: {tau, delta, topK} */
  constructor(gallery, matchCfg, smooth = DEFAULT_SMOOTH, gate = Q.LIVE_GATE) {
    this.gallery = gallery; this.matchCfg = matchCfg; this.smooth = smooth; this.gate = gate;
    this.reset();
  }
  reset() { this.tracker = new PrimaryFaceTracker(); this.track = null; this.win = []; }
  setGallery(g) { this.gallery = g; this.win = []; }

  step(obs) {
    const tid = this.tracker.update(obs.box);
    if (tid === null) return decision("no_face");
    if (tid !== this.track) { this.track = tid; this.win = []; }
    const reasons = obs.quality ? Q.check(obs.quality, this.gate) : ["no_quality"];
    let frameLabel = null, entry = null;
    if (!reasons.length && obs.emb) {
      const r = match(obs.emb, this.gallery, this.matchCfg);
      frameLabel = r.label;
      entry = { label: r.label, score: r.score };
    }
    this.win.push(entry);
    if (this.win.length > this.smooth.window) this.win.shift();
    const usable = this.win.filter((e) => e !== null);
    const counts = new Map();
    for (const e of usable) if (e.label !== UNKNOWN) {
      if (!counts.has(e.label)) counts.set(e.label, []);
      counts.get(e.label).push(e.score);
    }
    if (counts.size) {
      let bestLab = null, bestScores = [];
      for (const [lab, sc] of counts) if (sc.length > bestScores.length) { bestLab = lab; bestScores = sc; }  // first max, like Python max()
      if (bestScores.length >= this.smooth.minAgree) {
        const p = this.gallery.find((g) => g.id === bestLab);
        const conf = bestScores.reduce((a, b) => a + b, 0) / bestScores.length;
        return decision("known", bestLab, p.name, p.relationship, conf, frameLabel, tid, reasons);
      }
    }
    const best = usable.length ? Math.max(...usable.map((e) => e.score)) : 0;   // Python: max(default=0)
    const state = usable.length < this.smooth.minAgree ? "pending" : "unsure";
    return decision(state, null, null, null, best, frameLabel, tid, reasons);
  }
}

function decision(state, label = null, name = null, relationship = null, confidence = 0, frameLabel = null,
                  trackId = null, qualityReasons = []) {
  return { state, label, name, relationship, confidence, frameLabel, trackId, qualityReasons };
}
