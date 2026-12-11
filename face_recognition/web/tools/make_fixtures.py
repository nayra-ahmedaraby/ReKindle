"""Reference outputs from the Python pipeline, for the browser parity tests (LFW public images only).

    python web/tools/make_fixtures.py

web/fixtures/
  images/NNN.png, crops/NNN.png   input frame + the Python aligned crop
  images.json                     per image: condition, box, landmarks, det score, quality, embedding
  seq/NNN.png + seq.json          a short multi-person clip + gallery + Python Recognizer decisions per frame
  logic.json                      Python observations (no pixels) + decisions + enrollment selection,
                                  for the Node tests of the pure-JS logic
"""
import json
import os
import sys

import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from rekindle_face import evaluate as ev                                  # noqa: E402
from rekindle_face import quality as Q, stress                            # noqa: E402
from rekindle_face.detect import get_detector                        # noqa: E402
from rekindle_face.embed import ArcFaceEmbedder                           # noqa: E402
from rekindle_face.enroll_video import EnrollConfig, select_from_observations  # noqa: E402
from rekindle_face.gallery import Gallery                                 # noqa: E402
from rekindle_face.lfw import load_lfw                                    # noqa: E402
from rekindle_face.matcher import MatchConfig                             # noqa: E402
from rekindle_face.stream import FrameProcessor, Recognizer, TrackDecider  # noqa: E402
from rekindle_face.video import MotionConfig, synth_sequence              # noqa: E402

OUT = os.path.join(ROOT, "web", "fixtures")
THR = json.load(open("threshold_arcface-w600k_mbf_mediapipe_refine.json"))


def q_dict(q):
    return dict(facePx=q.face_px, sharpness=q.sharpness, brightness=q.brightness, yaw=q.yaw, pitch=q.pitch,
                rollDeg=q.roll_deg, detScore=q.det_score)


def on_canvas(img, w, h, x, y, scale=1.0):
    c = np.full((h, w, 3), 90, np.uint8)
    if scale != 1.0:
        img = np.asarray(Image.fromarray(img).resize((int(250 * scale),) * 2, Image.BILINEAR))
    c[y:y + img.shape[0], x:x + img.shape[1]] = img
    return c


def obs_dict(o):
    return dict(t=o.t, box=None if o.box is None else [float(v) for v in o.box],
                quality=None if o.quality is None else q_dict(o.quality),
                emb=None if o.emb is None else [round(float(v), 7) for v in o.emb])


def main():
    for d in ("images", "crops", "seq"):
        os.makedirs(os.path.join(OUT, d), exist_ok=True)
    images, labels, _ = load_lfw(10)
    _, test_ids = ev.split_identities(labels, seed=0)
    rng = np.random.default_rng(123)
    det = get_detector(THR["detector"])
    emb = ArcFaceEmbedder("w600k_mbf.onnx")

    # ---- single images: clean / occluded / small face in a wide frame (exercises refine)
    picks = rng.choice(np.flatnonzero(np.isin(labels, test_ids)), 48, replace=False)
    plan = ([("clean", None)] * 24 + [("sunglasses", stress.CONDITIONS["sunglasses"])] * 8
            + [("mask", stress.CONDITIONS["mask"])] * 8 + [("wide_frame", None)] * 8)
    recs = []
    for n, (ii, (cond, deg)) in enumerate(zip(picks, plan)):
        img = images[ii]
        if deg is not None:
            img = deg(img, np.random.default_rng(int(ii)))
        if cond == "wide_frame":
            img = on_canvas(img, 1280, 720, int(rng.integers(100, 900)), int(rng.integers(20, 300)), 1.6)
        d = det.detect(img)
        if d is None:
            continue
        from rekindle_face.align import align_face
        crop = align_face(img, d.landmarks, 112)
        e = emb.embed(crop[None])[0]
        q = Q.assess(crop, d.box, d.landmarks, d.score)
        name = f"{n:03d}"
        Image.fromarray(img).save(os.path.join(OUT, "images", name + ".png"))
        Image.fromarray(crop).save(os.path.join(OUT, "crops", name + ".png"))
        recs.append(dict(name=name, condition=cond, width=int(img.shape[1]), height=int(img.shape[0]),
                         box=[float(v) for v in d.box], landmarks=d.landmarks.tolist(), score=float(d.score),
                         quality=q_dict(q), embedding=[round(float(v), 7) for v in e]))
    json.dump(dict(model=THR["model"], images=recs), open(os.path.join(OUT, "images.json"), "w"))
    print(f"images: {len(recs)}")

    # ---- gallery of 3 people enrolled from synthetic clips (Python selection), then a clip:
    #      A walks in, leaves, a stranger appears, then B (who is enrolled)
    ids = rng.choice(test_ids, 4, replace=False)
    proc_all = FrameProcessor(det, emb, gate=Q.NO_GATE, embed_rejected=True)
    g = Gallery(THR["model"])
    enroll_logic = []
    for k, i in enumerate(ids[:3]):
        idx = np.flatnonzero(labels == i)
        clip = [on_canvas(fr, 400, 300, 75, 25) for ii in idx[:4]
                for fr in synth_sequence(images[ii], np.random.default_rng(int(ii)), MotionConfig(n_frames=8))]
        obs = [proc_all(f, t / 10) for t, f in enumerate(clip)]
        if k == 0:                                   # enrollment clip of p0 for the browser end-to-end test
            os.makedirs(os.path.join(OUT, "enroll_p0"), exist_ok=True)
            for t, f in enumerate(clip):
                Image.fromarray(f).save(os.path.join(OUT, "enroll_p0", f"{t:03d}.png"))
        embs, thumb, rep = select_from_observations(obs, EnrollConfig())
        g.enroll(f"p{k}", f"Person {k}", ["daughter", "friend", "nurse"][k], embs)
        enroll_logic.append(dict(person=f"p{k}", obs=[obs_dict(o) for o in obs],
                                 selected=[[round(float(v), 7) for v in e] for e in embs], thumb_index=int(thumb),
                                 consistency=rep.consistency, bins=rep.bins))
    seq_src = [(ids[0], 20), (None, 4), (ids[3], 20), (ids[1], 20)]
    frames = []
    for who, n in seq_src:
        if who is None:
            frames += [np.full((300, 400, 3), 90, np.uint8)] * n
            continue
        ii = np.flatnonzero(labels == who)[6]
        frames += [on_canvas(f, 400, 300, 75, 25) for f in synth_sequence(images[ii], np.random.default_rng(int(ii) + 5),
                                                                           MotionConfig(n_frames=n))]
    mcfg = MatchConfig(THR["tau"], THR["delta"], THR.get("top_k", 2))
    rec = Recognizer(FrameProcessor(det, emb), TrackDecider(g, mcfg))
    proc_live = FrameProcessor(det, emb)
    dec2 = TrackDecider(g, mcfg)
    seq, logic_obs, logic_dec = [], [], []
    for t, f in enumerate(frames):
        Image.fromarray(f).save(os.path.join(OUT, "seq", f"{t:03d}.png"))
        d, _ = rec.process(f, t / 10)
        seq.append(dict(state=d.state, label=d.label, frame_label=d.frame_label, confidence=d.confidence))
        o = proc_live(f, t / 10)
        logic_obs.append(obs_dict(o))
        d2 = dec2.step(o)
        logic_dec.append(dict(state=d2.state, label=d2.label, frame_label=d2.frame_label, confidence=d2.confidence))
    gal = [dict(id=pid, name=g.profile(pid).name, relationship=g.profile(pid).relationship,
                embeddings=[[round(float(v), 7) for v in e] for e in g.profile(pid).embeddings]) for pid in g.ids()]
    truth = ["p0"] * 20 + [None] * 4 + ["stranger"] * 20 + ["p1"] * 20
    json.dump(dict(gallery=gal, frames=len(frames), truth=truth, decisions=seq,
                   match=dict(tau=mcfg.tau, delta=mcfg.delta, topK=mcfg.top_k)),
              open(os.path.join(OUT, "seq.json"), "w"))
    json.dump(dict(gallery=gal, match=dict(tau=mcfg.tau, delta=mcfg.delta, topK=mcfg.top_k),
                   obs=logic_obs, decisions=logic_dec, enroll=enroll_logic),
              open(os.path.join(OUT, "logic.json"), "w"))
    print(f"sequence: {len(frames)} frames; states: " +
          ", ".join(f"{s}={sum(x['state'] == s for x in seq)}" for s in ("no_face", "pending", "unsure", "known")))

    # ---- hard clip: occluded faces, small in a 1280x720 frame (detector differences show up here)
    hard_src = [(ids[0], "mask", 20, "p0"), (ids[3], "sunglasses", 15, "stranger"), (ids[2], "sunglasses", 20, "p2")]
    frames, truth = [], []
    for who, cond, n, lab in hard_src:
        ii = np.flatnonzero(labels == who)[7]
        base = stress.CONDITIONS[cond](images[ii], np.random.default_rng(int(ii)))
        x, y = int(rng.integers(200, 800)), int(rng.integers(60, 340))
        frames += [on_canvas(f, 1280, 720, x, y, 1.2) for f in
                   synth_sequence(base, np.random.default_rng(int(ii) + 9), MotionConfig(n_frames=n))]
        truth += [lab] * n
    os.makedirs(os.path.join(OUT, "seq_hard"), exist_ok=True)
    rec = Recognizer(FrameProcessor(det, emb), TrackDecider(g, mcfg))
    hard = []
    for t, f in enumerate(frames):
        Image.fromarray(f).save(os.path.join(OUT, "seq_hard", f"{t:03d}.png"))
        d, _ = rec.process(f, t / 10)
        hard.append(dict(state=d.state, label=d.label, frame_label=d.frame_label, confidence=d.confidence))
    json.dump(dict(gallery=gal, frames=len(frames), truth=truth, decisions=hard,
                   match=dict(tau=mcfg.tau, delta=mcfg.delta, topK=mcfg.top_k)),
              open(os.path.join(OUT, "seq_hard.json"), "w"))
    print(f"hard sequence: {len(frames)} frames; states: " +
          ", ".join(f"{s}={sum(x['state'] == s for x in hard)}" for s in ("no_face", "pending", "unsure", "known")))


if __name__ == "__main__":
    main()
