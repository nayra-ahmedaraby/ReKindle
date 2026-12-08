// Per-frame face quality and the gates. Port of rekindle_face/quality.py (same numbers).

const PITCH_REF = (71.7366 - 51.6) / (92.285 - 51.6);

// Calibrated live gate (Stage 2 VAL): detector confidence + loose size/pose bounds.
export const LIVE_GATE = Object.freeze({
  minFacePx: 40, minSharpness: null, minBrightness: null, maxBrightness: null,
  maxAbsYaw: 0.6, maxAbsPitch: 0.3, maxAbsRollDeg: 30, minDetScore: 0.7,
});
export const ENROLL_GATE = Object.freeze({
  minFacePx: 60, minSharpness: 20, minBrightness: 50, maxBrightness: 215,
  maxAbsYaw: 0.8, maxAbsPitch: 0.3, maxAbsRollDeg: 30, minDetScore: 0.6,
});

/** crop: RGB Uint8Array 112*112*3 -> {sharpness, brightness} on the face interior [16:-16]. */
function cropStats(crop, size = 112) {
  const m = 16, n = size - 2 * m;
  const g = new Float32Array(n * n);
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
    const o = ((y + m) * size + (x + m)) * 3;
    g[y * n + x] = Math.fround(Math.fround(crop[o] * Math.fround(0.299)) + Math.fround(crop[o + 1] * Math.fround(0.587))
      + Math.fround(crop[o + 2] * Math.fround(0.114)));
  }
  let sum = 0;
  for (let i = 0; i < g.length; i++) sum += g[i];
  // Laplacian (4-neighbour) on the interior of the interior, population variance
  const L = [];
  for (let y = 1; y < n - 1; y++) for (let x = 1; x < n - 1; x++) {
    const i = y * n + x;
    L.push(g[i - n] + g[i + n] + g[i - 1] + g[i + 1] - 4 * g[i]);
  }
  let lm = 0;
  for (const v of L) lm += v;
  lm /= L.length;
  let lv = 0;
  for (const v of L) lv += (v - lm) * (v - lm);
  return { sharpness: lv / L.length, brightness: sum / g.length };
}

/** landmarks: [[x,y] x4 or x5] in canonical order -> {yaw, pitch, rollDeg}. */
export function poseFromLandmarks(p) {
  const [el, er, nose] = p;
  const mouth = p.length >= 5 ? [(p[3][0] + p[4][0]) / 2, (p[3][1] + p[4][1]) / 2] : p[3];
  const d = [er[0] - el[0], er[1] - el[1]];
  const iod = Math.hypot(d[0], d[1]) || 1;
  const roll = Math.atan2(d[1], d[0]) * 180 / Math.PI;
  const c = Math.cos(-roll * Math.PI / 180), s = Math.sin(-roll * Math.PI / 180);
  const mid = [(el[0] + er[0]) / 2, (el[1] + er[1]) / 2];
  const rot = (v) => [c * v[0] - s * v[1], s * v[0] + c * v[1]];
  const n = rot([nose[0] - mid[0], nose[1] - mid[1]]);
  const mo = rot([mouth[0] - mid[0], mouth[1] - mid[1]]);
  return { yaw: n[0] / iod, pitch: mo[1] > 1e-6 ? n[1] / mo[1] - PITCH_REF : 0, rollDeg: roll };
}

export function assess(crop, box, landmarks, detScore) {
  const { sharpness, brightness } = cropStats(crop);
  const { yaw, pitch, rollDeg } = poseFromLandmarks(landmarks);
  return { facePx: box[2] - box[0], sharpness, brightness, yaw, pitch, rollDeg, detScore };
}

/** Reasons the frame fails the gate ([] = usable). */
export function check(q, g) {
  const r = [];
  if (g.minFacePx != null && q.facePx < g.minFacePx) r.push("small");
  if (g.minSharpness != null && q.sharpness < g.minSharpness) r.push("blurry");
  if (g.minBrightness != null && q.brightness < g.minBrightness) r.push("dark");
  if (g.maxBrightness != null && q.brightness > g.maxBrightness) r.push("bright");
  if (g.maxAbsYaw != null && Math.abs(q.yaw) > g.maxAbsYaw) r.push("yaw");
  if (g.maxAbsPitch != null && Math.abs(q.pitch) > g.maxAbsPitch) r.push("pitch");
  if (g.maxAbsRollDeg != null && Math.abs(q.rollDeg) > g.maxAbsRollDeg) r.push("roll");
  if (g.minDetScore != null && q.detScore < g.minDetScore) r.push("low_conf");
  return r;
}

export function score(q) {
  return Math.log1p(Math.max(q.sharpness, 0)) - 2 * Math.abs(q.yaw) - 3 * Math.abs(q.pitch);
}
