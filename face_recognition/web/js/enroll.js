// Template selection from a guided enrollment clip. Port of select_from_observations in
// rekindle_face/enroll_video.py: enrollment gate -> drop outliers vs the medoid -> best frame per
// pose bin -> farthest-point sampling -> consistency check.

import * as Q from "./quality.js";
import { dot } from "./matcher.js";

export const POSE_BINS = ["front", "left", "right", "up", "down"];
export const ENROLL_CFG = Object.freeze({
  nSelect: 8, minSelect: 5, minConsistency: 0.30, outlierCos: 0.30, yawBin: 0.15, pitchBin: 0.08,
  gate: Q.ENROLL_GATE,
});

export class EnrollmentError extends Error {}

export function poseBin(q, cfg = ENROLL_CFG) {
  if (Math.abs(q.yaw) >= cfg.yawBin && Math.abs(q.yaw) / cfg.yawBin >= Math.abs(q.pitch) / cfg.pitchBin)
    return q.yaw < 0 ? "left" : "right";
  if (Math.abs(q.pitch) >= cfg.pitchBin) return q.pitch > 0 ? "down" : "up";
  return "front";
}

function median(a) {
  const s = [...a].sort((x, y) => x - y), n = s.length;
  return n % 2 ? s[(n - 1) / 2] : (s[n / 2 - 1] + s[n / 2]) / 2;
}

export function farthestPointSelect(E, seed, n) {
  const chosen = [...new Set(seed)].slice(0, n);
  if (!chosen.length) chosen.push(0);
  while (chosen.length < Math.min(n, E.length)) {
    let bestI = -1, bestD = -Infinity;
    for (let i = 0; i < E.length; i++) {
      if (chosen.includes(i)) continue;
      let mx = -Infinity;
      for (const c of chosen) mx = Math.max(mx, dot(E[i], E[c]));
      if (1 - mx > bestD) { bestD = 1 - mx; bestI = i; }
    }
    chosen.push(bestI);
  }
  return chosen;
}

export function usable(o, cfg = ENROLL_CFG) {
  return o.emb != null && o.quality != null && Q.check(o.quality, cfg.gate).length === 0;
}

/** obs: [{quality, emb}] -> {embeddings: Float32Array[], thumbIndex, report}. Throws EnrollmentError. */
export function selectFromObservations(obs, cfg = ENROLL_CFG) {
  const detected = obs.map((o, i) => (o.quality ? i : -1)).filter((i) => i >= 0);
  let use = detected.filter((i) => usable(obs[i], cfg));
  if (use.length < cfg.minSelect)
    throw new EnrollmentError(`Only ${use.length} clear frames (need ${cfg.minSelect}). ` +
      "Please record again in better light, facing the camera and moving slowly.");
  let E = use.map((i) => obs[i].emb);
  const sims = E.map((a) => E.map((b) => dot(a, b)));
  const med = sims.map(median);
  let medoid = 0;
  for (let i = 1; i < med.length; i++) if (med[i] > med[medoid]) medoid = i;
  const keep = sims[medoid].map((s) => s >= cfg.outlierCos);
  const nOut = keep.filter((k) => !k).length;
  use = use.filter((_, j) => keep[j]); E = E.filter((_, j) => keep[j]);
  if (use.length < cfg.minSelect)
    throw new EnrollmentError("The clip seems to contain more than one person. Please record again alone.");

  const qs = use.map((i) => Q.score(obs[i].quality));
  const bins = use.map((i) => poseBin(obs[i].quality, cfg));
  const order = qs.map((_, j) => j).sort((a, b) => qs[b] - qs[a] || a - b);   // stable, like argsort(-qs)
  const seed = [];
  for (const b of POSE_BINS) {
    const j = order.find((k) => bins[k] === b);
    if (j !== undefined) seed.push(j);
  }
  const pick = farthestPointSelect(E, seed, cfg.nSelect);
  const chosen = pick.map((j) => E[j]);
  const pair = [];
  for (let a = 0; a < chosen.length; a++) for (let b = a + 1; b < chosen.length; b++) pair.push(dot(chosen[a], chosen[b]));
  const consistency = pair.length ? median(pair) : 1;
  if (consistency < cfg.minConsistency)
    throw new EnrollmentError("The frames do not look like one person. Please record again.");
  const binCounts = Object.fromEntries(POSE_BINS.map((b) => [b, bins.filter((x) => x === b).length]));
  return {
    embeddings: chosen, thumbIndex: use[pick[0]],
    report: { frames: obs.length, detected: detected.length, usable: use.length + nOut, outliers: nOut,
              bins: binCounts, selected: pick.length, consistency },
  };
}
