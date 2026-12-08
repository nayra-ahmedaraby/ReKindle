"""Stage 3 (Step 6): real consented clips, locked operating point, per-clip outcomes.

    python run_stage3.py --threshold threshold_arcface-w600k_mbf_mediapipe.json
    python run_stage3.py --threshold ... --data real_data --pad-gallery 10

Reads real_data/consent.csv + real_data/clips/ (see STEP6_PROTOCOL.md). Writes, under
real_data/results/: stage3_results<tag>.csv (per condition), stage3_clips<tag>.csv (per clip
and rotation, person ids only), stage3_enroll<tag>.csv. Nothing about these people is written
outside the dataset folder.
"""
import argparse
import glob
import json
import os
import time

import pandas as pd

from rekindle_face import quality as Q
from rekindle_face import real_data as rd
from rekindle_face import real_eval as re_
from rekindle_face import video_eval as ve
from rekindle_face.config import run_tag, stress_cache_tag
from rekindle_face.matcher import MatchConfig

TARGETS = "Targets (per clip): ident>=0.90, fm_all<0.02, unknown>=0.95, name shown within 2 s."


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--threshold", required=True)
    ap.add_argument("--data", default="real_data")
    ap.add_argument("--variants", nargs="*", default=["vote3of5", "single_frame"])
    ap.add_argument("--pad-gallery", type=int, default=0,
                    help="also enroll this many LFW identities (needs the Stage 2 test cache)")
    ap.add_argument("--fps", type=float, default=10.0)
    ap.add_argument("--max-seconds", type=float, default=30.0)
    ap.add_argument("--no-cache", action="store_true", help="do not store per-frame embeddings")
    ap.add_argument("--no-ci", action="store_true")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()

    cfg = json.load(open(args.threshold))
    for k in ("ident_tol", "locked"):
        cfg.pop(k, None)
    mcfg = MatchConfig(tau=cfg["tau"], delta=cfg["delta"], top_k=cfg.get("top_k", 2))
    rcfg = re_.RealConfig(fps=args.fps, max_seconds=args.max_seconds, pad_gallery=args.pad_gallery,
                          seed=args.seed)
    tag, ctag = run_tag(cfg), stress_cache_tag(cfg)
    print(f"Stage 3 (real clips) | {cfg['model']} + {cfg['detector']} | tau={mcfg.tau} delta={mcfg.delta}")

    clips = rd.discover_clips(args.data)
    if clips.empty:
        raise SystemExit(f"no usable clips under {args.data}/clips (see STEP6_PROTOCOL.md)")
    enroll_rows, probes = clips[clips.kind == "enroll"], clips[clips.kind == "probe"]
    print(f"{clips.person_id.nunique()} participants | {len(enroll_rows)} enroll clips | "
          f"{len(probes)} probe clips: " + ", ".join(f"{c}={n}" for c, n in probes.condition.value_counts().items()))

    from rekindle_face.factory import build_pipeline
    detector, embedder = build_pipeline(cfg)
    detector = getattr(detector, "base", detector)

    def obs_for(row, fps, max_s):
        cp = None if args.no_cache else os.path.join(rd.cache_dir(args.data, ctag, row.person_id), row.clip + ".npz")
        return re_.clip_observations(row.path, detector, embedder, fps, max_s, cp)

    t0 = time.time()
    enroll_obs = {r.person_id: obs_for(r, rcfg.enroll_fps, 60.0) for r in enroll_rows.itertuples()}
    probe_obs = {}
    for n, r in enumerate(probes.itertuples()):
        probe_obs[f"{r.person_id}/{r.clip}"] = obs_for(r, rcfg.fps, rcfg.max_seconds)
        if (n + 1) % 10 == 0:
            print(f"  processed {n + 1}/{len(probes)} probe clips", flush=True)
    print(f"clips processed in {time.time() - t0:.0f} s")

    templates, enr = re_.enroll_all(enroll_obs)
    out_dir = os.path.join(args.data, "results")
    os.makedirs(out_dir, exist_ok=True)
    enr.to_csv(os.path.join(out_dir, f"stage3_enroll{tag}.csv"), index=False)
    print("\n== Enrollment ==")
    print(enr.round(3).to_string(index=False))

    distractors = None
    if args.pad_gallery:
        found = sorted(glob.glob(f"stage2_cache/{ctag}_*_test_enroll.npz"))
        if not found:
            raise SystemExit("--pad-gallery needs a Stage 2 test enrollment cache for this model (run run_stage2.py)")
        distractors = re_.lfw_distractors(found[0])
        print(f"gallery padded with {args.pad_gallery} of {len(distractors)} LFW identities per rotation")

    rows, per_clip = [], []
    for v in args.variants:
        gate, smooth = ve.VARIANTS[v]
        df = re_.run_clips(probes, probe_obs, templates, mcfg, smooth, gate, distractors, rcfg)
        df.insert(0, "variant", v)
        per_clip.append(df)
        for cond, sub in [("ALL", df)] + list(df.groupby("condition")):
            obs_c = [probe_obs[f"{p}/{c}"] for p, c in sub[["identity", "clip"]].drop_duplicates().values]
            row = dict(condition=cond, variant=v, **re_.summarize(sub), **re_.latency(obs_c),
                       **re_.gate_rejections(obs_c, gate))
            if v == "vote3of5" and not args.no_ci and sub.identity.nunique() >= 3:
                ci = ve.bootstrap_ci(sub, seed=args.seed)
                for k in ci.columns:
                    row[f"{k}_lo"], row[f"{k}_hi"] = ci.loc[0.025, k], ci.loc[0.975, k]
            rows.append(row)

    res = pd.DataFrame(rows)
    res.to_csv(os.path.join(out_dir, f"stage3_results{tag}.csv"), index=False)
    pc = pd.concat(per_clip, ignore_index=True)
    pc.to_csv(os.path.join(out_dir, f"stage3_clips{tag}.csv"), index=False)

    pd.set_option("display.width", 240)
    cols = ["condition", "variant", "n_people", "n_reg", "n_unreg", "track_ident", "track_fm_all",
            "unknown_rate", "named_within_2s", "t_name_p50", "frame_ident", "usable_frac", "face_frac",
            "total_p50", "total_p95"]
    print("\n== Per-clip results (rotations pooled) ==")
    print(res[[c for c in cols if c in res]].round(4).to_string(index=False))
    rej = [c for c in res.columns if c.startswith("rej_")]
    if rej:
        print("\n== Share of detected frames failing each gate check (vote3of5) ==")
        print(res[res.variant == "vote3of5"][["condition"] + rej].fillna(0).round(3).to_string(index=False))
    if "track_ident_lo" in res:
        print("\n== 95% CI (resampling people) ==")
        ci_cols = [c for c in res.columns if c.endswith("_lo") or c.endswith("_hi")]
        print(res[res.variant == "vote3of5"][["condition"] + ci_cols].round(4).to_string(index=False))
    wrong = pc[(pc.variant == "vote3of5") & (pc.outcome == "wrong")]
    if len(wrong):
        print("\n== Wrong names shown (vote3of5): person -> shown as ==")
        print(wrong.groupby(["identity", "wrong_as"]).size().rename("clips x rotations").to_string())
    n_clips = len(probes)
    print(f"\n{TARGETS}\nSmall-sample note: {n_clips} probe clips from {probes.person_id.nunique()} people. "
          f"With 0 false matches, the 95% upper bound is still ~{3 / max(n_clips, 1):.1%} (rule of three); "
          "rotations re-use the same clips, so they do not add independent evidence.")


if __name__ == "__main__":
    main()
