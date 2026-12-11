// Several-people logic (js/multi.js), no browser or models needed: node --test web/tests/*.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, existsSync } from "node:fs";

import { MultiFaceTracker, MultiTrackDecider, oneFacePerPerson, bannerText } from "../js/multi.js";
import { TrackDecider } from "../js/stream.js";
import { UNKNOWN, l2normalize } from "../js/matcher.js";

const CFG = { tau: 0.28, delta: 0.05, topK: 2 };
const GOOD = { facePx: 120, sharpness: 100, brightness: 120, yaw: 0, pitch: 0, rollDeg: 0, detScore: 0.95 };

// Deterministic random unit vectors: one direction per person, templates and probes nearby.
let seed = 7;
const rnd = () => ((seed = (seed * 1103515245 + 12345) % 2 ** 31) / 2 ** 31) * 2 - 1;
const randVec = () => l2normalize(Float32Array.from({ length: 512 }, rnd));
const near = (c, noise = 0.8) => { const n = randVec(); return l2normalize(Float32Array.from(c, (v, i) => v + noise * n[i])); };  // cos ~0.6 between two
const A = randVec(), B = randVec(), S = randVec();
const gallery = [
  { id: "a", name: "Ada", relationship: "daughter", embeddings: [near(A), near(A), near(A)] },
  { id: "b", name: "Ben", relationship: "son", embeddings: [near(B), near(B), near(B)] },
];
const face = (box, emb, quality = GOOD) => ({ box, quality, emb });
const LEFT = [100, 200, 300, 400], MID = [500, 200, 700, 400], RIGHT = [900, 200, 1100, 400];

test("tracker keeps each face's id across frames, whatever the detection order", () => {
  const tr = new MultiFaceTracker();
  const { ids: first } = tr.update([LEFT, RIGHT]);
  const { ids: second } = tr.update([[910, 205, 1110, 405], [105, 200, 305, 400]]);   // swapped order, moved a bit
  assert.deepEqual(second, [first[1], first[0]]);
  const { ids: third } = tr.update([LEFT, RIGHT, MID]);                             // a third person arrives
  assert.equal(new Set(third).size, 3);
  assert.ok(!first.includes(third[2]));
});

test("tracker ends a track after more than 3 missed frames", () => {
  const tr = new MultiFaceTracker();
  const [id] = tr.update([LEFT]).ids;
  for (let k = 0; k < 3; k++) assert.deepEqual(tr.update([]).dropped, []);
  assert.deepEqual(tr.update([]).dropped, [id]);
  assert.notEqual(tr.update([LEFT]).ids[0], id);
});

test("one face per person within a frame: the stronger match keeps the name", () => {
  const out = oneFacePerPerson([{ label: "a", score: 0.5 }, { label: "a", score: 0.7 }, null, { label: UNKNOWN, score: 0.1 }]);
  assert.equal(out[0].label, UNKNOWN);
  assert.ok(out[0].duplicate);
  assert.equal(out[1].label, "a");
  assert.equal(out[2], null);
  assert.equal(out[3].label, UNKNOWN);
});

test("two enrolled people and a stranger together: both named after 3 frames, stranger never", () => {
  const dec = new MultiTrackDecider(gallery, CFG);
  let ds;
  for (let k = 0; k < 6; k++) {
    ds = dec.step({ faces: [face(LEFT, near(A)), face(MID, near(S)), face(RIGHT, near(B))] });
    if (k < 2) assert.ok(ds.every((d) => d.state === "pending"), `frame ${k}`);
  }
  assert.deepEqual(ds.map((d) => d.state), ["known", "unsure", "known"]);
  assert.deepEqual(ds.map((d) => d.label), ["a", null, "b"]);
});

test("two faces that both look like the same person: only one is named", () => {
  const dec = new MultiTrackDecider(gallery, CFG);
  let ds;
  for (let k = 0; k < 6; k++) ds = dec.step({ faces: [face(LEFT, near(A)), face(RIGHT, near(A))] });
  assert.equal(ds.filter((d) => d.state === "known").length, 1);
  assert.equal(ds.filter((d) => d.label === "a").length, 1);
});

test("faces failing the quality gate are never named", () => {
  const dec = new MultiTrackDecider(gallery, CFG);
  let ds;
  for (let k = 0; k < 6; k++)
    ds = dec.step({ faces: [face(LEFT, near(A), { ...GOOD, facePx: 20 }), face(RIGHT, near(B))] });
  assert.equal(ds[0].state, "pending");
  assert.deepEqual(ds[0].qualityReasons, ["small"]);
  assert.equal(ds[1].label, "b");
});

test("banner lists names left to right as seen, mirrored for the front camera", () => {
  const ds = [
    { state: "known", name: "Ben", relationship: "son", box: RIGHT },
    { state: "unsure", box: MID },
    { state: "known", name: "Ada", relationship: "daughter", box: LEFT },
  ];
  assert.deepEqual(bannerText(ds), { state: "known", text: "Ada, your daughter · Ben, your son · 1 person I'm not sure about" });
  assert.equal(bannerText(ds, { mirrored: true }).text, "Ben, your son · Ada, your daughter · 1 person I'm not sure about");
  assert.deepEqual(bannerText([{ state: "unsure", box: LEFT }, { state: "unsure", box: RIGHT }]),
                   { state: "unsure", text: "I'm not sure who these 2 people are" });
  assert.deepEqual(bannerText([{ state: "pending", box: LEFT }]), { state: "pending", text: "Looking…" });
  assert.deepEqual(bannerText([]), { state: "no_face", text: "" });
  // Arabic names and relations are shown side by side, as on the single-person page
  assert.equal(bannerText([{ state: "known", name: "منى", relationship: "بنتك", box: LEFT }]).text, "منى · بنتك");
});

// With one face, the several-people decider must give the single-person app's decisions.
const HAVE = existsSync(new URL("../fixtures/logic.json", import.meta.url));
test("one face: same decisions as the single-person TrackDecider (Python observations)", { skip: !HAVE && "no fixtures" }, () => {
  const logic = JSON.parse(readFileSync(new URL("../fixtures/logic.json", import.meta.url)));
  const f32 = (a) => (a ? Float32Array.from(a) : null);
  const g = logic.gallery.map((p) => ({ ...p, embeddings: p.embeddings.map(f32) }));
  const single = new TrackDecider(g, logic.match), multi = new MultiTrackDecider(g, logic.match);
  let compared = 0;
  for (const o of logic.obs) {
    const ob = { ...o, emb: f32(o.emb) };
    const s = single.step(ob);
    const m = multi.step({ faces: ob.box ? [{ box: ob.box, quality: ob.quality, emb: ob.emb }] : [] });
    if (!ob.box) { assert.equal(s.state, "no_face"); assert.equal(m.length, 0); continue; }
    assert.equal(m[0].state, s.state);
    assert.equal(m[0].label, s.label);
    compared += 1;
  }
  assert.ok(compared > 20);
});
