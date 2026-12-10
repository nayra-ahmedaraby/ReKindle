"""Fixture for the several-people browser test (LFW public images only).

    python web/tools/make_multi_fixture.py

web/fixtures/multi/NNN.png  1280x720 frames: enrolled A (left), a stranger (middle), enrolled B (right),
                            a different photo of each every 8 frames, small hand-held jitter
web/fixtures/multi.json     gallery for A and B (5 enrollment photos each, embedded by the Python
                            pipeline; never the photos used in the frames) + Python's per-photo match
                            of every probe, as a reference for what the browser should show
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
from rekindle_face.align import align_face                                # noqa: E402
from rekindle_face.detect import get_detector                             # noqa: E402
from rekindle_face.embed import ArcFaceEmbedder                           # noqa: E402

OUT = os.path.join(ROOT, "web", "fixtures")
LFW_DIR = os.path.expanduser("~/scikit_learn_data/lfw_home/lfw_funneled")


def lfw_index(min_faces=10):
    """Same identity numbering as load_lfw (sklearn: sorted names with >= min_faces photos), without
    loading every image (that needs ~10 GB). -> {label: [jpg paths]}."""
    names = sorted(n for n in os.listdir(LFW_DIR) if os.path.isdir(os.path.join(LFW_DIR, n))
                   and len([f for f in os.listdir(os.path.join(LFW_DIR, n)) if f.endswith(".jpg")]) >= min_faces)
    return {k: sorted(os.path.join(LFW_DIR, n, f) for f in os.listdir(os.path.join(LFW_DIR, n)) if f.endswith(".jpg"))
            for k, n in enumerate(names)}


def read(path):
    return np.asarray(Image.open(path).convert("RGB"))[:250, :250]


THR = json.load(open("threshold_arcface-w600k_mbf_mediapipe_refine.json"))
W, H, SCALE, N_FRAMES, HOLD = 1280, 720, 1.4, 48, 8
SLOTS = [40, 465, 890]                      # left, middle, right (x of each 350 px photo)


def main():
    files = lfw_index(10)
    labels = np.array([k for k, v in files.items() for _ in v])
    _, test_ids = ev.split_identities(labels, seed=0)
    rng = np.random.default_rng(321)
    det = get_detector(THR["detector"])
    emb = ArcFaceEmbedder("w600k_mbf.onnx")

    def embed(img):
        d = det.detect(img)
        return None if d is None else emb.embed(align_face(img, d.landmarks, 112)[None])[0]

    people = rng.choice([i for i in test_ids if (labels == i).sum() >= 5 + N_FRAMES // HOLD], 3, replace=False)
    roles = {"A": people[0], "stranger": people[1], "B": people[2]}
    gallery, probes = [], {}
    for role, pid in roles.items():
        idx = rng.permutation(files[pid])
        if role != "stranger":
            E = [e for e in (embed(read(i)) for i in idx[:5]) if e is not None]
            gallery.append(dict(id=f"person-{role}", name=role, relationship="test",
                                embeddings=[[round(float(v), 7) for v in e] for e in E]))
        probes[role] = idx[5:5 + N_FRAMES // HOLD]          # never an enrollment photo

    # Python reference: what each probe photo matches on its own (top-2 mean, tau, delta)
    G = {g["id"]: np.array(g["embeddings"], np.float32) for g in gallery}
    ref = {}
    for role, idx in probes.items():
        rows = []
        for i in idx:
            e = embed(read(i))
            if e is None:
                rows.append(None); continue
            sc = {k: float(np.sort(v @ e)[::-1][:2].mean()) for k, v in G.items()}
            rows.append(sc)
        ref[role] = rows

    os.makedirs(os.path.join(OUT, "multi"), exist_ok=True)
    for t in range(N_FRAMES):
        frame = np.full((H, W, 3), 90, np.uint8)
        k = t // HOLD
        for x, role in zip(SLOTS, ["A", "stranger", "B"]):
            img = Image.fromarray(read(probes[role][k])).resize((int(250 * SCALE),) * 2, Image.BILINEAR)
            dx, dy = (int(v) for v in rng.integers(-6, 7, 2))
            frame[185 + dy:185 + dy + img.size[1], x + dx:x + dx + img.size[0]] = np.asarray(img)
        Image.fromarray(frame).save(os.path.join(OUT, "multi", f"{t:03d}.png"))
    json.dump(dict(model=THR["model"], tau=THR["tau"], delta=THR["delta"], gallery=gallery,
                   layout=["A", "stranger", "B"], reference_scores=ref),
              open(os.path.join(OUT, "multi.json"), "w"))
    print("people:", {r: str(p) for r, p in roles.items()})
    for role, rows in ref.items():
        print(role, [None if r is None else {k: round(v, 3) for k, v in r.items()} for r in rows])


if __name__ == "__main__":
    main()
