"""Plumbing tests with a dummy detector/embedder (no torch, no network): python tests/test_stress.py"""
import os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PIL import Image
from rekindle_face import evaluate as ev
from rekindle_face import stress
from rekindle_face.embed import l2_normalize
from rekindle_face.pipeline import embed_images


class DummyDetector:  # "fails" on very dark frames, like a real detector would
    def crop(self, img):
        if img.mean() < 30:
            return None
        r0, r1, c0, c1 = stress.FACE_BOX
        return np.asarray(Image.fromarray(img[r0:r1, c0:c1]).resize((32, 32)))


class DummyEmbedder:
    dim = 48
    def embed(self, crops):
        x = crops.reshape(len(crops), 4, 8, 4, 8, 3).mean(axis=(2, 4)).reshape(len(crops), -1)
        return l2_normalize(x - x.mean(axis=1, keepdims=True))


def make_images(n_ids=40, per_id=12, seed=0):
    rng = np.random.default_rng(seed)
    imgs, labels = [], []
    for i in range(n_ids):
        base = np.asarray(Image.fromarray(rng.integers(0, 255, (4, 4, 3), dtype=np.uint8)).resize((250, 250), Image.BICUBIC), np.float32)
        for _ in range(per_id):
            x = base + rng.normal(0, 12, base.shape) + rng.normal(0, 8)
            imgs.append(np.clip(x, 0, 255).astype(np.uint8)); labels.append(i)
    return np.stack(imgs), np.array(labels)


def test_degradations():
    img, _ = make_images(2, 2)
    img, rng = img[0], np.random.default_rng(0)
    for name, fn in stress.CONDITIONS.items():
        out = fn(img, np.random.default_rng(0))
        assert out.shape == img.shape and out.dtype == np.uint8, name
        assert not np.array_equal(out, img), name
        assert np.array_equal(out, fn(img, np.random.default_rng(0))), f"{name} not deterministic"
    assert stress.CONDITIONS["dark_mid"](img, rng).mean() < img.mean() * 0.4
    m = stress.CONDITIONS["mask"](img, rng)           # change confined to the face box
    r0, r1, c0, c1 = stress.FACE_BOX
    assert np.array_equal(m[:r0], img[:r0]) and np.array_equal(m[:, :c0], img[:, :c0])


def test_conditions_pipeline():
    imgs, labels = make_images()
    det, emb = DummyDetector(), DummyEmbedder()
    clean, mask = embed_images(imgs, det, emb)
    assert mask.all()
    val_ids, test_ids = ev.split_identities(labels)
    t = ev.build_probe_table(clean, labels, val_ids, n_trials=30)
    row, feasible = ev.pick_threshold(ev.sweep(t))
    conds = {k: stress.CONDITIONS[k] for k in ("blur_s2", "dark_severe", "mask")}
    df = stress.evaluate_conditions(imgs, labels, clean, det, emb, float(row.tau), float(row.delta),
                                    conds, max_per_id=12, n_trials=30)
    d = df.set_index("condition")
    assert d.loc["dark_severe", "det_fail"] > 0.9            # detector fails on dark frames
    assert d.loc["dark_severe", "fm_all"] <= d.loc["clean", "fm_all"] + 1e-9   # missed faces never create false matches
    assert d.loc["dark_severe", "ident"] < 0.1               # ...but they cost identification
    assert d.loc["clean", "det_fail"] == 0
    print(df.round(3).to_string(index=False))
    print(stress.sweep_enrollment(clean, labels, test_ids, row.tau, row.delta, sizes=(1, 3, 5), n_trials=20).round(3))
    print(stress.sweep_gallery(clean, labels, test_ids, row.tau, row.delta, ks=(1, 3, 10), n_trials=20).round(3))


if __name__ == "__main__":
    test_degradations(); test_conditions_pipeline(); print("OK")


def test_occlusion_experiment():
    from rekindle_face import occlusion as oc
    imgs, labels = make_images(n_ids=50, per_id=14, seed=3)
    det, emb = DummyDetector(), DummyEmbedder()
    clean, _ = embed_images(imgs, det, emb)
    sub = stress.subset_indices(labels, 14)
    cond = {n: stress.embed_degraded(imgs, sub, stress.CONDITIONS[n], det, emb)[0] for n in oc.SEEN + oc.UNSEEN}
    df = oc.run(clean[sub], labels[sub], cond, 0.9, 0.0, n_trials=20)
    assert set(df.enrollment) == {"clean_only", "with_aug"} and set(df.policy) == {"fixed", "global", "oracle"}
    g = df[(df.policy == "global")].set_index(["enrollment", "probe"])
    # augmenting with the same occluder style must not hurt that style's identification
    assert g.loc[("with_aug", "mask"), "ident"] >= g.loc[("clean_only", "mask"), "ident"] - 1e-9
    # augmented templates must not change the clean-probe trial structure much
    assert abs(g.loc[("with_aug", "clean"), "ident"] - g.loc[("clean_only", "clean"), "ident"]) < 0.2
    s = oc.summarize(df)
    assert len(s) == 6
    print(s.round(3).to_string(index=False))


if __name__ == "__main__":
    test_occlusion_experiment(); print("OK2")
