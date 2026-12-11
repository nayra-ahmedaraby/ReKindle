"""Stage 2: video-like evaluation (per track) at a locked Stage 1 operating point.

    python run_stage2.py --threshold threshold_arcface-w600k_mbf_mediapipe.json
    python run_stage2.py --threshold ... --split val          # for tuning gate / smoothing
Outputs (tag = model/detector, split): stage2_results<tag>_<split>.csv (every condition x variant),
stage2_enroll<tag>_<split>.csv, stage2_latency<tag>_<split>.csv. Observations are cached
under stage2_cache/ (embeddings + quality numbers of LFW only; no pixels).
"""
import argparse
import json

import pandas as pd

from rekindle_face import evaluate as ev
from rekindle_face import stress
from rekindle_face import video_eval as ve
from rekindle_face.config import run_tag, stress_cache_tag
from rekindle_face.matcher import MatchConfig

CONDITIONS = ["clean"] + stress.QUICK


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--threshold", required=True)
    ap.add_argument("--split", default="test", choices=["test", "val"])
    ap.add_argument("--conditions", nargs="*", default=CONDITIONS)
    ap.add_argument("--variants", nargs="*", default=list(ve.VARIANTS))
    ap.add_argument("--trials", type=int, default=20)
    ap.add_argument("--gallery-size", type=int, default=10)
    ap.add_argument("--frames", type=int, default=20)
    ap.add_argument("--fps", type=float, default=10.0)
    ap.add_argument("--tracks-per-id", type=int, default=3)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--min-faces", type=int, default=10)
    ap.add_argument("--no-ci", action="store_true")
    args = ap.parse_args()

    cfg = json.load(open(args.threshold))
    for k in ("ident_tol", "locked"):
        cfg.pop(k, None)
    mcfg = MatchConfig(tau=cfg["tau"], delta=cfg["delta"], top_k=cfg.get("top_k", 2))
    s2 = ve.Stage2Config(n_frames=args.frames, fps=args.fps, tracks_per_id=args.tracks_per_id,
                         trials=args.trials, gallery_size=args.gallery_size, seed=args.seed)
    tag, ctag = run_tag(cfg), stress_cache_tag(cfg)
    print(f"Stage 2 | {cfg['model']} + {cfg['detector']} | tau={mcfg.tau} delta={mcfg.delta} | split={args.split}")

    from rekindle_face.factory import build_pipeline
    from rekindle_face.lfw import load_lfw

    images, labels, _ = load_lfw(args.min_faces)
    val_ids, test_ids = ev.split_identities(labels, seed=args.seed)
    plan = ve.make_plan(labels, test_ids if args.split == "test" else val_ids, s2)
    detector, embedder = build_pipeline(cfg)
    detector = getattr(detector, "base", detector)          # need detect() + landmarks, we align ourselves

    def cpath(name):
        return f"stage2_cache/{ctag}_{s2.cache_key()}_{args.split}_{name}.npz"

    print(f"{len(plan)} identities, {sum(len(p) for _, p in plan.values())} probe tracks per condition")
    print("enrollment clips ...", flush=True)
    enroll = ve.build_cache(cpath("enroll"), images, plan, detector, embedder, s2, "enroll")
    templates, enr = ve.enrollment_templates(enroll)
    enr.to_csv(f"stage2_enroll{tag}_{args.split}.csv", index=False)
    print(f"  enrolled {int(enr.ok.sum())}/{len(enr)} | usable frames/clip "
          f"{enr.usable.mean():.1f}/{enr.frames.mean():.0f} | consistency {enr.consistency.mean():.3f}")

    rows, lat = [], []
    for cond in args.conditions:
        print(f"condition {cond} ...", flush=True)
        arr = ve.build_cache(cpath(cond), images, plan, detector, embedder, s2, "probe",
                             None if cond == "clean" else stress.CONDITIONS[cond])
        lat.append(dict(condition=cond, **ve.latency_table(arr)))
        tracks = ve.unpack(arr)
        for v in args.variants:
            gate, smooth = ve.VARIANTS[v]
            df = ve.run_tracks(tracks, arr["ident"], templates, mcfg, smooth, gate, s2)
            row = dict(condition=cond, variant=v, **ve.summarize(df))
            if v == "vote3of5" and not args.no_ci:
                ci = ve.bootstrap_ci(df, seed=args.seed)
                for k in ci.columns:
                    row[f"{k}_lo"], row[f"{k}_hi"] = ci.loc[0.025, k], ci.loc[0.975, k]
            rows.append(row)
            print(f"  {v:16s} ident={row['track_ident']:.3f} fm_all={row['track_fm_all']:.4f} "
                  f"unk={row['unknown_rate']:.4f} named<=2s={row['named_within_2s']:.3f} "
                  f"| frame ident={row['frame_ident']:.3f} fm={row['frame_fm_all']:.4f}", flush=True)

    res = pd.DataFrame(rows)
    res.to_csv(f"stage2_results{tag}_{args.split}.csv", index=False)
    pd.DataFrame(lat).to_csv(f"stage2_latency{tag}_{args.split}.csv", index=False)
    pd.set_option("display.width", 220)
    cols = ["condition", "variant", "track_ident", "track_fm_all", "track_fm_reg", "unknown_rate",
            "named_within_2s", "t_name_p50", "frame_ident", "frame_fm_all", "usable_frac"]
    print("\n== Per-track results ==")
    print(res[cols].round(4).to_string(index=False))
    print("\n== Per-frame processing latency (ms, this CPU, batch 1) ==")
    print(pd.DataFrame(lat).round(1).to_string(index=False))
    print("\nTargets (per track): ident>=0.90, fm_all<0.02, unknown>=0.95, latency <= 2 s.")


if __name__ == "__main__":
    main()
