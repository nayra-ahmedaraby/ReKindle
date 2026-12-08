"""Stage 1 driver: LFW -> embeddings (cached) -> open-set sweep on val -> report on test.

    python run_stage1.py                                     # FaceNet vggface2 (as before)
    python run_stage1.py --embedder arcface --arcface-path w600k_r50.onnx

Each setup gets its own files (lfw_embeddings_<tag>.npz, threshold_<tag>.json, sweep_val_<tag>.csv),
so runs never overwrite each other. Pass the matching threshold file to run_stress.py /
run_occlusion.py.
"""
import argparse
import json
import os
from pathlib import Path

import numpy as np

from rekindle_face import evaluate as ev
from rekindle_face.config import embedding_cache_path, run_tag, threshold_path


def get_embeddings(cfg, cache, min_faces):
    if os.path.exists(cache):
        z = np.load(cache, allow_pickle=False)
        return z["embs"], z["labels"], int(z["n_missed"])
    from rekindle_face.factory import build_pipeline
    from rekindle_face.lfw import load_lfw
    from rekindle_face.pipeline import embed_images

    images, labels, _ = load_lfw(min_faces)
    detector, embedder = build_pipeline(cfg)
    embs, mask = embed_images(images, detector, embedder)
    labels, n_missed = labels[mask], int((~mask).sum())
    np.savez_compressed(cache, embs=embs, labels=labels, n_missed=n_missed, det=mask)  # embeddings only
    return embs, labels, n_missed


def _pick(df, ident_tol):
    row, feasible = ev.pick_threshold(df, ident_tol=ident_tol)
    return float(row.tau), float(row.delta), row, feasible


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--embedder", default="facenet", choices=["facenet", "arcface"])
    ap.add_argument("--model", default="vggface2", choices=["vggface2", "casia-webface"],
                    help="FaceNet pretrained weights (ignored for arcface)")
    ap.add_argument("--arcface-path", help=".onnx file for --embedder arcface")
    ap.add_argument("--flip", action="store_true", help="flip test-time augmentation")
    ap.add_argument("--detector", default="mtcnn", choices=["mtcnn", "mediapipe", "mediapipe_refine"])
    ap.add_argument("--min-faces", type=int, default=10)
    ap.add_argument("--trials", type=int, default=200)
    ap.add_argument("--enroll", type=int, default=5)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--ident-tol", type=float, default=0.0,
                    help="pick the lowest-false-match feasible point within this much of the best identification")
    ap.add_argument("--tau", type=float, help="lock the operating point (with --delta) instead of picking on VAL")
    ap.add_argument("--delta", type=float)
    args = ap.parse_args()
    if (args.tau is None) != (args.delta is None):
        ap.error("--tau and --delta go together")

    cfg = dict(embedder=args.embedder, model=args.model, flip=args.flip, detector=args.detector,
               arcface_path=args.arcface_path)
    if args.embedder == "arcface":
        if not args.arcface_path:
            ap.error("--arcface-path is required with --embedder arcface")
        cfg["model"] = "arcface-" + Path(args.arcface_path).stem
    tag = run_tag(cfg)
    print("config:", cfg, "| file tag:", tag or "(default)")

    embs, labels, n_missed = get_embeddings(cfg, embedding_cache_path(cfg), args.min_faces)
    print(f"{len(embs)} embeddings, {len(np.unique(labels))} identities, {n_missed} images with no detection")
    print("verification:", json.dumps(ev.verification_report(embs, labels), indent=2))

    val_ids, test_ids = ev.split_identities(labels, seed=args.seed)
    kw = dict(n_trials=args.trials, n_enroll=args.enroll)
    val = ev.build_probe_table(embs, labels, val_ids, seed=args.seed + 1, **kw)
    test = ev.build_probe_table(embs, labels, test_ids, seed=args.seed + 2, **kw)

    df = ev.sweep(val)
    df.to_csv(f"sweep_val{tag}.csv", index=False)
    if args.tau is not None:
        tau, delta = args.tau, args.delta
        m_val = ev.metrics(val, tau, delta)
        print(f"\nLOCKED operating point: tau={tau:.2f} delta={delta:.2f}")
        print("VAL row:", {k: round(float(m_val[k]), 4) for k in ("ident", "fm_all", "fm_shown", "unknown_rate")})
    else:
        tau, delta, row, feasible = _pick(df, args.ident_tol)
        print(f"\nchosen on VAL (feasible with slack={feasible}): tau={tau:.2f} delta={delta:.2f} ident_tol={args.ident_tol}")
        print("VAL row:", {k: round(float(row[k]), 4) for k in ("ident", "fm_all", "fm_shown", "unknown_rate") if k in row})

    m = ev.metrics(test, tau, delta)
    print("\nTEST metrics:", json.dumps({k: round(v, 4) for k, v in m.items()}, indent=2))
    print("targets met:", ev.meets_targets(m))
    print("identity-bootstrap 95% CI:\n", ev.bootstrap_ci(test, tau, delta).round(4))
    json.dump(dict(tau=tau, delta=delta, top_k=2, ident_tol=args.ident_tol, locked=args.tau is not None, **cfg), open(threshold_path(cfg), "w"), indent=2)
    print("saved", threshold_path(cfg))


if __name__ == "__main__":
    main()
