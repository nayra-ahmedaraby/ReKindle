// Enrolling someone who is already in the gallery (no browser, no models, no fixtures):
//   node --test web/tests/duplicate.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";

import { match, findDuplicate, l2normalize } from "../js/matcher.js";
import { TrackDecider } from "../js/stream.js";

const CFG = { tau: 0.28, delta: 0.05, topK: 2 };
let seed = 7;
const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648 - 0.5;
const person = () => l2normalize(Float32Array.from({ length: 512 }, rnd));
const view = (base, noise = 0.06) => l2normalize(base.map((x) => x + noise * rnd()));   // same person, cosine ~0.6-0.9
const views = (base, n = 6) => Array.from({ length: n }, () => view(base));

const ahmed = person(), sara = person(), stranger = person();
const gallery = [
  { id: "a1", name: "Ahmed", relationship: "son", embeddings: views(ahmed) },
  { id: "s1", name: "Sara", relationship: "daughter", embeddings: views(sara) },
];

test("the bug: a second profile of the same person makes them unknown", () => {
  assert.equal(match(view(ahmed), gallery, CFG).label, "a1");
  const twice = [...gallery, { id: "a2", name: "Ahmed", embeddings: views(ahmed) }];
  const r = match(view(ahmed), twice, CFG);
  assert.equal(r.label, "unknown");
  assert.equal(r.reason, "low_margin");
});

test("a new recording of an enrolled person is found as a duplicate", () => {
  const d = findDuplicate(views(ahmed), gallery, CFG);
  assert.equal(d.id, "a1");
  assert.ok(d.score >= CFG.tau);
  assert.equal(findDuplicate(views(sara), gallery, CFG).id, "s1");
});

test("a new person is not a duplicate", () => {
  assert.equal(findDuplicate(views(stranger), gallery, CFG), null);
  assert.equal(findDuplicate(views(ahmed), [], CFG), null);
  assert.equal(findDuplicate([], gallery, CFG), null);
});

test("a couple of stray frames do not make a duplicate, most frames do", () => {
  const mostlyNew = [...views(stranger, 5), view(ahmed)];          // 1 of 6 looks like Ahmed
  assert.equal(findDuplicate(mostlyNew, gallery, CFG), null);
  const mostlyAhmed = [...views(ahmed, 4), ...views(stranger, 2)];  // 4 of 6
  assert.equal(findDuplicate(mostlyAhmed, gallery, CFG).id, "a1");
});

test("replacing the profile keeps the person recognised by the live vote", () => {
  const dup = findDuplicate(views(ahmed), gallery, CFG);
  const replaced = gallery.map((p) => (p.id === dup.id ? { ...p, embeddings: views(ahmed) } : p));
  assert.equal(replaced.length, 2);                                 // replaced, not added
  const dec = new TrackDecider(replaced, CFG);
  const q = { face_px: 120, sharpness: 100, brightness: 120, yaw: 0, pitch: 0, roll_deg: 0, det_score: 0.95 };
  let last;
  for (let k = 0; k < 5; k++) last = dec.step({ t: k / 10, box: [100, 100, 220, 220], quality: q, emb: view(ahmed) });
  assert.equal(last.state, "known");
  assert.equal(last.name, "Ahmed");
});
