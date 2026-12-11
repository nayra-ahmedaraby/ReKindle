// Open-set cosine matching. Port of rekindle_face/matcher.py: per-person score = mean of the
// top-k template similarities; a name is shown only if best >= tau AND best - second >= delta.

export const UNKNOWN = "unknown";

export function l2normalize(v) {
  let s = 0;
  for (let i = 0; i < v.length; i++) s += v[i] * v[i];
  const n = Math.sqrt(s) || 1e-12;
  const out = new Float32Array(v.length);
  for (let i = 0; i < v.length; i++) out[i] = v[i] / n;
  return out;
}

export function dot(a, b) {
  let s = 0;
  for (let i = 0; i < a.length; i++) s += a[i] * b[i];
  return s;
}

/** templates: Float32Array[] of one person -> mean of top-k cosine similarities. */
export function personScore(probe, templates, topK = 2) {
  const sims = templates.map((t) => dot(probe, t)).sort((x, y) => y - x);
  const k = Math.min(topK, sims.length);
  let s = 0;
  for (let i = 0; i < k; i++) s += sims[i];
  return s / k;
}

/** gallery: [{id, embeddings: Float32Array[]}] -> {label, score, margin, reason}. */
export function match(probe, gallery, { tau, delta, topK = 2 }) {
  if (!gallery.length) return { label: UNKNOWN, score: -Infinity, margin: 0, reason: "empty_gallery" };
  const scores = gallery.map((p) => personScore(probe, p.embeddings, topK));
  let best = 0;
  for (let j = 1; j < scores.length; j++) if (scores[j] > scores[best]) best = j;
  let second = -Infinity;
  for (let j = 0; j < scores.length; j++) if (j !== best && scores[j] > second) second = scores[j];
  const s1 = scores[best];
  const margin = scores.length > 1 ? s1 - second : Infinity;
  if (s1 < tau) return { label: UNKNOWN, score: s1, margin, reason: "low_score" };
  if (margin < delta) return { label: UNKNOWN, score: s1, margin, reason: "low_margin" };
  return { label: gallery[best].id, score: s1, margin, reason: "ok" };
}

/** Is the person in these new templates already in the gallery?
 *  Two profiles of one person score the same on every frame, so the margin rule would answer
 *  "unknown" for that person for ever. Enrollment calls this first and replaces instead of adding.
 *  A profile counts when at least half of the new templates reach tau against it; of several,
 *  the one with the highest mean score. -> {id, score, agree} | null.
 *  Port of Gallery.find_duplicate in rekindle_face/gallery.py. */
export function findDuplicate(embeddings, gallery, { tau, topK = 2 }) {
  let found = null;
  for (const p of gallery) {
    if (!p.embeddings.length || !embeddings.length) continue;
    const scores = embeddings.map((e) => personScore(e, p.embeddings, topK));
    const agree = scores.filter((s) => s >= tau).length;
    const mean = scores.reduce((a, b) => a + b, 0) / scores.length;
    if (agree * 2 >= scores.length && (!found || mean > found.score)) found = { id: p.id, score: mean, agree };
  }
  return found;
}
