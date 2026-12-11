"""Stage 3 / Step 6: evaluation on real consented clips at the locked operating point.

Protocol (no tuning on these clips - tau, delta, gate and smoothing stay as locked on LFW val):
  * every participant with role 'enroll' is enrolled from their own enroll clip, with the
    same video-enrollment code the app uses;
  * leave-one-out rotations: in rotation h, participant h is NOT enrolled, everyone else is.
    All probe clips are run in every rotation, so each person is a registered face in N-1
    rotations and a stranger in one; 'stranger'-role participants are strangers always;
  * optionally the gallery is padded with LFW identities (`pad_gallery`) so the app has a
    realistic number of enrolled people for a stranger to be confused with;
  * one clip = one encounter: the clip runs through the live decision code from its first
    frame; outcome 'wrong' if any wrong name is ever shown, 'correct' if the right name was
    shown, 'unknown' otherwise (same rule as Stage 2, so the metrics are comparable).
Per-frame observations are cached per clip (embeddings + quality numbers, no pixels) under
the dataset's own cache/ so that withdrawing a person deletes them too.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import quality as Q
from . import video_eval as ve
from .enroll_video import EnrollConfig, EnrollmentError, select_from_observations
from .gallery import Gallery
from .matcher import UNKNOWN, MatchConfig
from .stream import FrameObs, FrameProcessor, PrimaryFaceTracker, SmoothConfig, TrackDecider
from .video import read_video


@dataclass(frozen=True)
class RealConfig:
    fps: float = 10.0               # frames per second fed to the recognizer (the app's rate)
    enroll_fps: float = 10.0
    max_seconds: float = 30.0       # a probe clip is cut after this
    pad_gallery: int = 0            # extra LFW identities enrolled alongside the real people
    seed: int = 0


# ----------------------------------------------------------------------------- observations
def clip_observations(path: str, detector, embedder, fps: float, max_seconds: float,
                      cache_path: str | None = None) -> list[FrameObs]:
    """Decode -> FrameProcessor (no gate, every detected face embedded so any gate can be
    replayed). Frames are dropped as they are processed. Cached if cache_path is given; the
    cache is invalidated when the clip file changes (size + mtime)."""
    st = os.stat(path)
    stamp = np.array([st.st_size, int(st.st_mtime)], np.int64)
    if cache_path and os.path.exists(cache_path):
        with np.load(cache_path, allow_pickle=False) as z:
            if np.array_equal(z["stamp"], stamp) and z["fps"] == fps:
                return _restore({k: z[k] for k in z.files})
    proc = FrameProcessor(detector, embedder, gate=Q.NO_GATE, embed_rejected=True)
    obs = [proc(f, t) for t, f in read_video(path, fps, max_frames=int(round(max_seconds * fps)))]
    if not obs:
        raise IOError(f"{path}: no frames decoded")
    if cache_path:
        arr = ve._pack([obs], getattr(embedder, "dim", 512))
        arr.update(t=np.array([o.t for o in obs], np.float32), stamp=stamp, fps=np.float32(fps))
        os.makedirs(os.path.dirname(cache_path), exist_ok=True)
        np.savez_compressed(cache_path, **arr)
    return obs


def _restore(arr: dict) -> list[FrameObs]:
    obs = ve.unpack(arr)[0]
    for o, t in zip(obs, arr["t"]):
        o.t = float(t)
    return obs


# ----------------------------------------------------------------------------- enrollment
def enroll_all(enroll_obs: dict[str, list[FrameObs]], ecfg: EnrollConfig = EnrollConfig()):
    """person_id -> templates (None if rejected) and a report table."""
    templates, rows = {}, []
    for pid, obs in enroll_obs.items():
        try:
            embs, _, rep = select_from_observations(obs, ecfg)
            templates[pid] = embs
            rows.append(dict(person_id=pid, ok=True, frames=rep.frames, detected=rep.detected,
                             usable=rep.usable, outliers=rep.outliers, selected=rep.selected,
                             consistency=round(rep.consistency, 3),
                             **{f"bin_{b}": c for b, c in rep.bins.items()}))
        except EnrollmentError as e:
            templates[pid] = None
            rows.append(dict(person_id=pid, ok=False, frames=len(obs), reason=str(e)))
    return templates, pd.DataFrame(rows)


def lfw_distractors(stage2_enroll_npz: str) -> dict[str, np.ndarray]:
    """LFW enrollment templates from a Stage 2 cache (same model + detector), as gallery padding."""
    with np.load(stage2_enroll_npz, allow_pickle=False) as z:
        arr = {k: z[k] for k in z.files}
    t, _ = ve.enrollment_templates(arr)
    return {f"lfw{i}": e for i, e in t.items() if e is not None}


# ----------------------------------------------------------------------------- replay
def rotations(templates: dict, strangers_only: list[str]) -> list[str | None]:
    """Held-out person per rotation (None = everyone enrolled, used only when there is a
    single enrollee and there are stranger-role participants)."""
    enrolled = sorted(p for p, t in templates.items() if t is not None)
    if len(enrolled) >= 2:
        return enrolled
    if len(enrolled) == 1 and strangers_only:
        return [None]
    raise ValueError("need at least 2 enrolled participants, or 1 plus a stranger-role participant")


def run_clips(clips: pd.DataFrame, probe_obs: dict[str, list[FrameObs]], templates: dict,
              match_cfg: MatchConfig, smooth: SmoothConfig, gate: Q.QualityConfig,
              distractors: dict | None = None, cfg: RealConfig = RealConfig()) -> pd.DataFrame:
    """clips: probe rows of discover_clips (key = person_id/clip). One row per (rotation, clip)."""
    strangers = sorted(clips[clips.role == "stranger"].person_id.unique())
    rots = rotations(templates, strangers)
    dkeys = sorted(distractors or {})
    rows = []
    for r, held in enumerate(rots):
        g = Gallery("eval")
        for pid in sorted(p for p, t in templates.items() if t is not None and p != held):
            g.enroll(pid, pid, "", templates[pid])
        if cfg.pad_gallery and dkeys:
            rng = np.random.default_rng([cfg.seed, 7, r])
            for k in rng.choice(dkeys, min(cfg.pad_gallery, len(dkeys)), replace=False):
                g.enroll(str(k), str(k), "", distractors[k])
        reg = set(g.ids())
        dec = TrackDecider(g, match_cfg, smooth, gate, PrimaryFaceTracker())
        for c in clips.itertuples():
            obs = probe_obs[f"{c.person_id}/{c.clip}"]
            dec.reset()
            ds = [dec.step(o) for o in obs]
            rows.append(_outcome(r, held, c, obs, ds, c.person_id in reg))
    return pd.DataFrame(rows)


def _outcome(r, held, c, obs, ds, is_reg) -> dict:
    true = c.person_id
    shown = [d.label for d in ds if d.state == "known"]
    wrong_as = sorted({lab for lab in shown if lab != true})
    if is_reg:
        outcome = "wrong" if wrong_as else ("correct" if true in shown else "unknown")
    else:
        outcome = "wrong" if shown else "unknown"
    first_face = next((o.t for o in obs if o.box is not None), None)
    k = next((n for n, d in enumerate(ds) if d.state == "known" and d.label == true), None)
    t_name = (obs[k].t - first_face + obs[k].ms.get("total", 0.0) / 1e3) if k is not None else np.nan
    fl = [d.frame_label for d in ds]
    return dict(rotation=r, held_out=held or "", identity=true, clip=c.clip, condition=c.condition,
                registered=is_reg, outcome=outcome, wrong_as=" ".join(wrong_as), t_name=t_name,
                frames=len(obs), frames_face=sum(o.box is not None for o in obs),
                frames_usable=sum(x is not None for x in fl),
                frame_correct=sum(x == true for x in fl) if is_reg else 0,
                frame_wrong=sum(x not in (None, UNKNOWN) and x != true for x in fl))


# ----------------------------------------------------------------------------- reporting
def summarize(df: pd.DataFrame) -> dict:
    s = ve.summarize(df)
    reg, unreg = df[df.registered], df[~df.registered]
    n_clips = len(df.drop_duplicates(["identity", "clip"]))
    s.update(n_people=df.identity.nunique(), n_clips=n_clips, n_reg=len(reg), n_unreg=len(unreg),
             face_frac=df.frames_face.sum() / max(df.frames.sum(), 1),
             fm_upper_if_zero=3.0 / max(n_clips, 1))
    return s


def gate_rejections(obs_list: list[list[FrameObs]], gate: Q.QualityConfig) -> dict:
    """Share of detected frames failing each gate check (tells which limit real data hits)."""
    reasons, n = {}, 0
    for obs in obs_list:
        for o in obs:
            if o.quality is None:
                continue
            n += 1
            for why in Q.check(o.quality, gate):
                reasons[why] = reasons.get(why, 0) + 1
    return {f"rej_{k}": v / max(n, 1) for k, v in sorted(reasons.items())}


def latency(obs_list: list[list[FrameObs]]) -> dict:
    tot = np.array([o.ms.get("total", 0.0) for obs in obs_list for o in obs])
    emb = np.array([o.ms.get("embed", 0.0) for obs in obs_list for o in obs if o.emb is not None])
    out = dict(total_p50=float(np.median(tot)), total_p95=float(np.percentile(tot, 95)))
    if len(emb):
        out.update(embed_p50=float(np.median(emb)))
    return out
