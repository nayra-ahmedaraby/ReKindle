"""Can sunglasses + masks be in scope without giving up reliability?

Needs lfw_embeddings.npz + threshold.json from run_stage1.py. Reuses stress_cache/ from
run_stress.py (sunglasses/mask/patch_25pct are already cached if you ran it with the
same --max-per-id/--seed); only the two held-out occluders are new.

    python run_occlusion.py                                   # FaceNet (threshold.json)
    python run_occlusion.py --threshold threshold_arcface-w600k_r50.json
Outputs: occlusion_results<tag>.csv (every condition x policy x enrollment), occlusion_summary<tag>.csv
"""
import argparse
import json

import numpy as np
import pandas as pd

from rekindle_face import occlusion as oc
from rekindle_face import stress
from rekindle_face.config import embedding_cache_path, run_tag, stress_cache_tag


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default=None)
    ap.add_argument("--threshold", default="threshold.json")
    ap.add_argument("--max-per-id", type=int, default=15)   # keep equal to run_stress.py to reuse its cache
    ap.add_argument("--trials", type=int, default=100)
    ap.add_argument("--n-enroll", type=int, default=5)
    ap.add_argument("--n-aug", type=int, default=2, help="augmented templates per occluder type")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--ident-tol", type=float, default=None,
                    help="threshold picker: accept this much less identification for fewer false matches "
                         "(default: value stored in the threshold file, else 0)")
    ap.add_argument("--min-faces", type=int, default=10)
    args = ap.parse_args()

    cfg = json.load(open(args.threshold))
    ident_tol = args.ident_tol if args.ident_tol is not None else cfg.pop("ident_tol", 0.0)
    cfg.pop("ident_tol", None)
    z = np.load(args.cache or embedding_cache_path(cfg), allow_pickle=False)
    embs, cl = z["embs"], z["labels"]
    assert int(z["n_missed"]) == 0, "cache dropped images; rerun run_stage1.py"

    from rekindle_face.factory import build_pipeline
    from rekindle_face.lfw import load_lfw

    images, labels, _ = load_lfw(args.min_faces)
    assert len(images) == len(embs) and (labels == cl).all(), "cache does not match LFW order"
    sub = stress.subset_indices(labels, args.max_per_id, args.seed)
    detector, embedder = build_pipeline(cfg)

    cond, det_fail = {}, {}
    for name in oc.SEEN + oc.UNSEEN:
        print("embedding", name, flush=True)
        e, det = stress.cached_condition_embeddings(images, sub, name, stress.CONDITIONS[name], detector,
                                                    embedder, args.seed, args.max_per_id, "stress_cache",
                                                    stress_cache_tag(cfg))
        cond[name], det_fail[name] = e, 1 - det.mean()

    df = oc.run(embs[sub], labels[sub], cond, cfg["tau"], cfg["delta"], n_trials=args.trials,
                n_enroll=args.n_enroll, n_aug_per_type=args.n_aug, seed=args.seed, ident_tol=ident_tol)
    summ = oc.summarize(df)
    tag = run_tag(cfg)
    df.to_csv(f"occlusion_results{tag}.csv", index=False)
    summ.to_csv(f"occlusion_summary{tag}.csv", index=False)
    pd.set_option("display.width", 220)
    print("\ndetector miss rate per condition:", {k: round(v, 3) for k, v in det_fail.items()})
    print("\n== Does every condition meet the targets? (test identities) ==")
    print(summ.round(4).to_string(index=False))
    print("\n== Per-condition detail ==")
    print(df.round(4).to_string(index=False))
    print("\nTargets: ident>=0.90, fm_all<0.02, unknown>=0.95. Reliable = 'global' policy, with_aug, unseen_ok=True.")


if __name__ == "__main__":
    main()
