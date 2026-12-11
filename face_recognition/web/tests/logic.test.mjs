// Pure-JS logic vs the Python reference (no browser, no models): node --test web/tests/*.mjs
// Fed the SAME observations Python produced, the JS tracker/vote, matcher, pose and enrollment
// selection must give the same answers.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, existsSync } from "node:fs";

import { TrackDecider } from "../js/stream.js";
import { match } from "../js/matcher.js";
import { poseFromLandmarks } from "../js/quality.js";
import { selectFromObservations, EnrollmentError } from "../js/enroll.js";
import { estimateSimilarity, templateFor, warp } from "../js/align.js";

const fx = (f) => JSON.parse(readFileSync(new URL(`../fixtures/${f}`, import.meta.url)));
const HAVE = existsSync(new URL("../fixtures/logic.json", import.meta.url));
if (!HAVE) console.log("# fixtures missing: run `python web/tools/make_fixtures.py` (needs LFW + models); parity tests skipped");
const skip = { skip: !HAVE && "no fixtures" };
const logic = HAVE ? fx("logic.json") : { gallery: [], obs: [], decisions: [], enroll: [], match: {} };
const images = HAVE ? fx("images.json") : { images: [] };
const f32 = (a) => (a ? Float32Array.from(a) : null);
const gallery = logic.gallery.map((p) => ({ ...p, embeddings: p.embeddings.map(f32) }));
const obs = (o) => ({ ...o, emb: f32(o.emb) });

test("track decisions identical to Python on the same observations", skip, () => {
  const dec = new TrackDecider(gallery, logic.match);
  logic.obs.forEach((o, k) => {
    const d = dec.step(obs(o)), p = logic.decisions[k];
    assert.equal(d.state, p.state, `frame ${k} state`);
    assert.equal(d.label, p.label, `frame ${k} label`);
    assert.equal(d.frameLabel, p.frame_label, `frame ${k} frame label`);
    assert.ok(Math.abs(d.confidence - p.confidence) < 1e-5, `frame ${k} confidence`);
  });
});

test("matcher: unknown by default, margin rule, empty gallery", skip, () => {
  const e = gallery[0].embeddings[0];
  assert.equal(match(e, gallery, logic.match).label, "p0");
  assert.equal(match(e, [], logic.match).reason, "empty_gallery");
  assert.equal(match(e, gallery, { ...logic.match, tau: 1.01 }).reason, "low_score");
  const twin = [gallery[0], { ...gallery[0], id: "twin" }];               // identical people -> margin 0
  assert.equal(match(e, twin, logic.match).reason, "low_margin");
});

test("pose proxies identical to Python", skip, () => {
  for (const r of images.images) {
    const p = poseFromLandmarks(r.landmarks);
    assert.ok(Math.abs(p.yaw - r.quality.yaw) < 1e-9 && Math.abs(p.pitch - r.quality.pitch) < 1e-9
      && Math.abs(p.rollDeg - r.quality.rollDeg) < 1e-9, r.name);
  }
});

test("enrollment selection identical to Python", skip, () => {
  for (const en of logic.enroll) {
    const r = selectFromObservations(en.obs.map(obs));
    assert.equal(r.embeddings.length, en.selected.length, en.person);
    r.embeddings.forEach((e, i) => {
      const ref = en.selected[i];
      let d = 0;
      for (let j = 0; j < e.length; j++) d = Math.max(d, Math.abs(e[j] - ref[j]));
      assert.ok(d < 1e-6, `${en.person} template ${i}`);
    });
    assert.equal(r.thumbIndex, en.thumb_index);
    assert.ok(Math.abs(r.report.consistency - en.consistency) < 1e-5);
    assert.deepEqual(r.report.bins, en.bins);
  }
  assert.throws(() => selectFromObservations(logic.enroll[0].obs.slice(0, 3).map(obs)), EnrollmentError);
});

test("similarity transform and warp: identity and known shift", () => {
  const t = templateFor(4);
  const M = estimateSimilarity(t.map(([x, y]) => [2 * x + 5, 2 * y - 3]), t);
  assert.ok(Math.abs(M[0][0] - 0.5) < 1e-12 && Math.abs(M[0][1]) < 1e-12 && Math.abs(M[0][2] + 2.5) < 1e-9);
  const w = 4, h = 4, rgba = new Uint8Array(w * h * 4);            // PIL probe: cols 0,100,255,255
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) rgba[(y * w + x) * 4] = [0, 100, 255, 255][x];
  const out = warp(rgba, w, h, [[1, 0, -0.25], [0, 1, 0]], 4);     // sample at +0.25 px
  assert.deepEqual([0, 1, 2, 3].map((x) => out[(4 + x) * 3]), [25, 138, 255, 255]);   // PIL gives this
});
