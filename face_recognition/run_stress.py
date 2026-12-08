"""Stress-test the Stage 1 operating point.

Needs the outputs of run_stage1.py (lfw_embeddings.npz, threshold.json).

    python run_stress.py              # all 16 conditions
    python run_stress.py --quick      # 8 conditions, one severity per family
Each condition re-detects + re-embeds ~1-2k images (cached under stress_cache/), so the
first run takes a few minutes per condition on CPU, much less on a GPU.
"""
import argparse
import json

import numpy as np
import pandas as pd

from rekindle_face import evaluate as ev
from rekindle_face import stress
from rekindle_face.config import embedding_cache_path, run_tag, stress_cache_tag


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default=None, help="default follows the config in the threshold file")
    ap.add_argument("--threshold", default="threshold.json")
    ap.add_argument("--max-per-id", type=int, default=15)
    ap.add_argument("--trials", type=int, default=100)
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--only", nargs="*", help="run just these condition names")
    ap.add_argument("--skip-sweeps", action="store_true")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--ident-tol", type=float, default=None,
                    help="threshold picker: accept this much less identification for fewer false matches "
                         "(default: value stored in the threshold file, else 0)")
    ap.add_argument("--min-faces", type=int, default=10)
    ap.add_argument("--out", default=None, help="default stress_results<tag>.csv")
    args = ap.parse_args()

    cfg = json.load(open(args.threshold))
    tau, delta = cfg["tau"], cfg["delta"]
    ident_tol = args.ident_tol if args.ident_tol is not None else cfg.pop("ident_tol", 0.0)
    cfg.pop("ident_tol", None)
    z = np.load(args.cache or embedding_cache_path(cfg), allow_pickle=False)
    embs, cl = z["embs"], z["labels"]
    assert int(z["n_missed"]) == 0, "cache dropped images; delete it and rerun run_stage1.py"

    from rekindle_face.factory import build_pipeline
    from rekindle_face.lfw import load_lfw

    images, labels, _ = load_lfw(args.min_faces)
    assert len(images) == len(embs) and (labels == cl).all(), "cache does not match LFW order"
    names = args.only or (stress.QUICK if args.quick else list(stress.CONDITIONS))
    conds = {n: stress.CONDITIONS[n] for n in names}

    print(f"operating point from clean validation: tau={tau} delta={delta} ({cfg['model']})")
    detector, embedder = build_pipeline(cfg)
    df = stress.evaluate_conditions(images, labels, embs, detector, embedder, tau, delta, conds,
                                    max_per_id=args.max_per_id, n_trials=args.trials, seed=args.seed,
                                    cache_dir="stress_cache", cache_tag=stress_cache_tag(cfg),
                                    ident_tol=ident_tol)
    df.to_csv(args.out or f"stress_results{run_tag(cfg)}.csv", index=False)
    pd.set_option("display.width", 200)
    print("\n== Fixed operating point vs retuned-per-condition (test identities) ==")
    print(df.round(4).to_string(index=False))
    print("\nTargets: ident>=0.90, fm_all<0.02, unknown>=0.95. 'meets' = fixed point, 're_meets' = retuned.")

    if not args.skip_sweeps:
        _, test_ids = ev.split_identities(labels, seed=args.seed)
        print("\n== Enrollment size (clean probes, fixed tau/delta) ==")
        print(stress.sweep_enrollment(embs, labels, test_ids, tau, delta, seed=args.seed).round(4).to_string(index=False))
        print("\n== Gallery size (clean probes, fixed tau/delta) ==")
        print(stress.sweep_gallery(embs, labels, test_ids, tau, delta, seed=args.seed).round(4).to_string(index=False))


if __name__ == "__main__":
    main()
