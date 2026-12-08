"""Stage 2 harness: per-track open-set evaluation on video-like sequences.

Protocol (mirrors Stage 1, per track instead of per photo)
  * Identities are split val/test exactly as in Stage 1; thresholds come from the Stage 1
    threshold file and are NOT re-tuned here. Gate/smoothing settings may be tuned on val only.
  * Per identity, `enroll_images` photos become one guided enrollment clip (clean), the next
    `tracks_per_id` photos each become a probe track (one per condition).
  * A trial enrolls `gallery_size` random identities (a care circle); every probe track of every
    identity in the split is then played through the live decision code. Tracks of enrolled people
    are "registered", all others "unregistered" (~90% with 10 of ~95 test identities).
  * Track outcome: registered -> "correct" if its name is shown at some point and no other name
    ever is; "wrong" if any other name is shown at any frame. Unregistered -> "wrong" if any name is
    ever shown, else "unknown". So one wrong frame on the overlay makes the whole track a false match.
  * Frame-level figures (no smoothing, no tracking) are reported alongside for comparison.

Cache: per-frame observations (embedding, quality numbers, box, timings) of the PUBLIC benchmark
data only, under stage2_cache/. No pixels are stored. Every detected frame is embedded, so any
gate at least as strict as "no gate" can be replayed without re-running the models.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import quality as Q
from .enroll_video import EnrollConfig, EnrollmentError, select_from_observations
from .gallery import Gallery
from .matcher import UNKNOWN, MatchConfig
from .stream import FrameObs, FrameProcessor, PrimaryFaceTracker, SmoothConfig, TrackDecider
from .video import MotionConfig, synth_sequence

MS_KEYS = ("detect", "align", "embed", "total")


@dataclass(frozen=True)
class Stage2Config:
    n_frames: int = 20                 # probe track length (2 s at 10 fps)
    fps: float = 10.0                  # frames processed per second
    tracks_per_id: int = 3
    enroll_images: int = 5
    enroll_frames_per_image: int = 6   # 5 x 6 = 30-frame enrollment clip
    trials: int = 20
    gallery_size: int = 10
    seed: int = 0

    def cache_key(self) -> str:
        return (f"s{self.seed}_f{self.n_frames}_t{self.tracks_per_id}"
                f"_e{self.enroll_images}x{self.enroll_frames_per_image}")


# ----------------------------------------------------------------------------- plan + cache
def make_plan(labels: np.ndarray, ids, cfg: Stage2Config) -> dict[int, tuple[np.ndarray, np.ndarray]]:
    """identity -> (enrollment image indices, probe image indices). Deterministic."""
    rng = np.random.default_rng([cfg.seed, 7])
    plan = {}
    for i in sorted(int(x) for x in ids):
        idx = rng.permutation(np.flatnonzero(labels == i))
        e = idx[: cfg.enroll_images]
        p = idx[cfg.enroll_images: cfg.enroll_images + cfg.tracks_per_id]
        if len(p):
            plan[i] = (e, p)
    return plan


def _pack(tracks: list[list[FrameObs]], dim: int) -> dict:
    n, T = len(tracks), max(len(t) for t in tracks)
    emb = np.zeros((n, T, dim), np.float32)
    has_emb = np.zeros((n, T), bool)
    q = np.full((n, T, len(Q.QUALITY_FIELDS)), np.nan, np.float32)
    box = np.full((n, T, 4), np.nan, np.float32)
    ms = np.zeros((n, T, len(MS_KEYS)), np.float32)
    for j, tr in enumerate(tracks):
        for k, o in enumerate(tr):
            if o.emb is not None:
                emb[j, k], has_emb[j, k] = o.emb, True
            if o.quality is not None:
                q[j, k] = o.quality.as_array()
            if o.box is not None:
                box[j, k] = o.box
            ms[j, k] = [o.ms.get(key, 0.0) for key in MS_KEYS]
    return dict(emb=emb, has_emb=has_emb, q=q, box=box, ms=ms)


def unpack(arr: dict) -> list[list[FrameObs]]:
    out = []
    for j in range(arr["emb"].shape[0]):
        tr = []
        for k in range(arr["emb"].shape[1]):
            has_face = not np.isnan(arr["box"][j, k, 0])
            tr.append(FrameObs(
                t=0.0,
                box=arr["box"][j, k] if has_face else None,
                quality=Q.FaceQuality.from_array(arr["q"][j, k]) if has_face else None,
                emb=arr["emb"][j, k] if arr["has_emb"][j, k] else None,
                ms=dict(zip(MS_KEYS, arr["ms"][j, k].tolist()))))
        out.append(tr)
    return out


def build_cache(path: str, images, plan, detector, embedder, cfg: Stage2Config, kind: str,
                degrade=None, log=print) -> dict:
    """kind 'probe': one track per probe image (degraded by `degrade`).
    kind 'enroll': one clean clip per identity from its enrollment images."""
    if os.path.exists(path):
        with np.load(path, allow_pickle=False) as z:
            return {k: z[k] for k in z.files}
    proc = FrameProcessor(detector, embedder, gate=Q.NO_GATE, embed_rejected=True)
    tracks, ident, img_idx = [], [], []
    for n_done, (i, (e_idx, p_idx)) in enumerate(plan.items()):
        if kind == "enroll":
            m = MotionConfig(n_frames=cfg.enroll_frames_per_image)
            tr = [proc(f, 0.0) for ii in e_idx
                  for f in synth_sequence(images[ii], np.random.default_rng([cfg.seed, int(ii), 17]), m)]
            tracks.append(tr); ident.append(i); img_idx.append(int(e_idx[0]))
        else:
            m = MotionConfig(n_frames=cfg.n_frames)
            for ii in p_idx:
                frames = synth_sequence(images[ii], np.random.default_rng([cfg.seed, int(ii), 11]), m,
                                        degrade, np.random.default_rng([cfg.seed, int(ii), 13]))
                tracks.append([proc(f, k / cfg.fps) for k, f in enumerate(frames)])
                ident.append(i); img_idx.append(int(ii))
        if log and (n_done + 1) % 20 == 0:
            log(f"    {kind}: {n_done + 1}/{len(plan)} identities", flush=True)
    arr = _pack(tracks, getattr(embedder, "dim", 512))
    arr.update(ident=np.array(ident), img=np.array(img_idx))
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    np.savez_compressed(path, **arr)
    return arr


# ----------------------------------------------------------------------------- replay
def enrollment_templates(enroll_arr: dict, ecfg: EnrollConfig = EnrollConfig()):
    """identity -> (k, D) templates (None if the clip was rejected), plus a report table."""
    templates, rows = {}, []
    for j, tr in enumerate(unpack(enroll_arr)):
        i = int(enroll_arr["ident"][j])
        try:
            embs, _, rep = select_from_observations(tr, ecfg)
            templates[i] = embs
            rows.append(dict(identity=i, ok=True, frames=rep.frames, detected=rep.detected, usable=rep.usable,
                             outliers=rep.outliers, selected=rep.selected, consistency=rep.consistency,
                             **{f"bin_{b}": c for b, c in rep.bins.items()}))
        except EnrollmentError as e:
            templates[i] = None
            rows.append(dict(identity=i, ok=False, reason=str(e)))
    return templates, pd.DataFrame(rows)


def run_tracks(tracks: list[list[FrameObs]], ident: np.ndarray, templates: dict, match_cfg: MatchConfig,
               smooth: SmoothConfig, gate: Q.QualityConfig, cfg: Stage2Config) -> pd.DataFrame:
    eligible = np.array(sorted(i for i, t in templates.items() if t is not None))
    rows = []
    for trial in range(cfg.trials):
        rng = np.random.default_rng([cfg.seed, 101, trial])
        reg = set(int(x) for x in rng.choice(eligible, min(cfg.gallery_size, len(eligible)), replace=False))
        g = Gallery("eval")
        for i in sorted(reg):
            g.enroll(str(i), str(i), "", templates[i])
        dec = TrackDecider(g, match_cfg, smooth, gate, PrimaryFaceTracker())
        for j, tr in enumerate(tracks):
            dec.reset()
            true, is_reg = str(int(ident[j])), int(ident[j]) in reg
            ds = [dec.step(o) for o in tr]
            shown = [d.label for d in ds if d.state == "known"]
            if is_reg:
                wrong = any(lab != true for lab in shown)
                outcome = "wrong" if wrong else ("correct" if true in shown else "unknown")
            else:
                outcome = "wrong" if shown else "unknown"
            k = next((n for n, d in enumerate(ds) if d.state == "known" and d.label == true), None)
            t_name = (k + 1) / cfg.fps + tr[k].ms.get("total", 0.0) / 1e3 if k is not None else np.nan
            fl = [d.frame_label for d in ds]
            rows.append(dict(trial=trial, track=j, identity=int(ident[j]), registered=is_reg, outcome=outcome,
                             t_name=t_name, frames=len(tr),
                             frames_usable=sum(x is not None for x in fl),
                             frame_correct=sum(x == true for x in fl) if is_reg else 0,
                             frame_wrong=sum(x not in (None, UNKNOWN) and x != true for x in fl)))
    return pd.DataFrame(rows)


def summarize(df: pd.DataFrame, max_s: float = 2.0) -> dict:
    reg, unreg = df[df.registered], df[~df.registered]
    named = reg[reg.outcome == "correct"].t_name
    return dict(
        track_ident=(reg.outcome == "correct").mean(),
        track_fm_all=(df.outcome == "wrong").mean(),
        track_fm_reg=(reg.outcome == "wrong").mean(),
        unknown_rate=(unreg.outcome == "unknown").mean(),
        named_within_2s=(reg.t_name <= max_s).mean(),
        t_name_p50=float(named.median()) if len(named) else np.nan,
        t_name_p95=float(named.quantile(0.95)) if len(named) else np.nan,
        frame_ident=reg.frame_correct.sum() / max(reg.frames.sum(), 1),
        frame_fm_all=df.frame_wrong.sum() / max(df.frames.sum(), 1),
        usable_frac=df.frames_usable.sum() / max(df.frames.sum(), 1),
        n_tracks=len(df), reg_share=len(reg) / max(len(df), 1))


def bootstrap_ci(df: pd.DataFrame, n_boot: int = 300, seed: int = 0,
                 keys=("track_ident", "track_fm_all", "unknown_rate")) -> pd.DataFrame:
    """95% CI resampling identities (all their tracks, in all trials) with replacement."""
    rng = np.random.default_rng(seed)
    ids = df.identity.unique()
    groups = {i: g for i, g in df.groupby("identity")}
    rows = []
    for _ in range(n_boot):
        pick = rng.choice(ids, len(ids), replace=True)
        s = summarize(pd.concat([groups[i] for i in pick], ignore_index=True))
        rows.append({k: s[k] for k in keys})
    return pd.DataFrame(rows).quantile([0.025, 0.975])


def latency_table(arr: dict) -> dict:
    ms = arr["ms"].reshape(-1, len(MS_KEYS))
    out = {}
    for n, key in enumerate(MS_KEYS):
        v = ms[:, n][ms[:, 3] > 0]
        out[f"{key}_p50"], out[f"{key}_p95"] = float(np.median(v)), float(np.percentile(v, 95))
    return out


VARIANTS = {   # name -> (gate, smoothing). "off" gate still needs a detected face.
    "vote3of5": (Q.QualityConfig(), SmoothConfig(5, 3, "vote")),
    "vote3of5_nogate": (Q.NO_GATE, SmoothConfig(5, 3, "vote")),
    "bestk3": (Q.QualityConfig(), SmoothConfig(5, 3, "best_k", 3)),
    "single_frame": (Q.QualityConfig(), SmoothConfig(1, 1, "vote")),
}
