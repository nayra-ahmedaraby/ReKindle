"""Synthetic sanity tests (no model, no network): python tests/test_core.py"""
import os, sys, tempfile
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from rekindle_face import evaluate as ev
from rekindle_face.embed import l2_normalize
from rekindle_face.gallery import Gallery
from rekindle_face.matcher import MatchConfig, match


def synth(n_ids=60, per_id=12, d=64, noise=0.35, seed=0):
    rng = np.random.default_rng(seed)
    centers = l2_normalize(rng.normal(size=(n_ids, d)))
    labels = np.repeat(np.arange(n_ids), per_id)
    embs = l2_normalize(centers[labels] + noise * rng.normal(size=(len(labels), d)) / np.sqrt(d) * 3)
    return embs, labels, centers


def test_matcher_and_gallery():
    embs, labels, centers = synth()
    g = Gallery("synthetic")
    for i in range(3):
        g.enroll(f"p{i}", f"Person {i}", "friend", embs[labels == i][:5])
    cfg = MatchConfig(tau=0.5, delta=0.05)
    assert match(embs[labels == 0][7], g, cfg).label == "p0"
    r = match(embs[labels == 40][0], g, cfg)
    assert r.label == "unknown" and r.reason in ("low_score", "low_margin")
    # exact duplicate profile -> zero margin -> must refuse to guess
    g.enroll("p0_dup", "Dup", "friend", embs[labels == 0][:5])
    assert match(embs[labels == 0][7], g, cfg).reason == "low_margin"
    # save/load round trip + delete
    with tempfile.TemporaryDirectory() as t:
        path = os.path.join(t, "g.npz"); g.save(path); g2 = Gallery.load(path)
        assert g2.ids() == g.ids() and np.allclose(g2.profile("p1").embeddings, g.profile("p1").embeddings)
    assert g.delete("p1") and "p1" not in g.ids() and not g.delete("p1")
    assert match(np.zeros(64, np.float32) + 1 / 8, Gallery("x"), cfg).reason == "empty_gallery"


def test_eval_pipeline():
    embs, labels, _ = synth()
    val_ids, test_ids = ev.split_identities(labels)
    assert not set(val_ids) & set(test_ids)
    val = ev.build_probe_table(embs, labels, val_ids, n_trials=30)
    test = ev.build_probe_table(embs, labels, test_ids, n_trials=30, seed=5)
    # monotonic sanity: raising tau can only reduce accepts
    lo, hi = ev.metrics(val, 0.3, 0.0), ev.metrics(val, 0.8, 0.0)
    assert hi["unreg_accepted"] <= lo["unreg_accepted"]
    # accounting identity: every registered probe is correct / wrong-name / unknown
    m = ev.metrics(test, 0.5, 0.05)
    assert abs(m["ident"] + m["reg_wrong_name"] + m["reg_unknown"] - 1) < 1e-9
    row, feasible = ev.pick_threshold(ev.sweep(val))
    assert feasible, row
    print("chosen:", row[["tau", "delta"]].to_dict(), "test:", {k: round(v, 3) for k, v in ev.metrics(test, row.tau, row.delta).items()})
    print(ev.bootstrap_ci(test, row.tau, row.delta, n_boot=50).round(3))
    print(ev.verification_report(embs, labels, n_pairs=2000))


if __name__ == "__main__":
    test_matcher_and_gallery(); test_eval_pipeline(); print("OK")
