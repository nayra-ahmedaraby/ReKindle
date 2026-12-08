"""Enrollment from a short guided video (~10 s, front/left/right/up/down).

  frames -> FrameProcessor (enrollment gate: sharp, well lit, any pose within limits)
         -> drop outliers (a second person stepping into the clip)
         -> pick templates: best frontal frame, then the best frame of each other pose bin,
            then farthest-point sampling for diversity, up to n_select (5-10)
         -> consistency check on the picked set
         -> Gallery.enroll(embeddings, thumbnail)
Only the selected embeddings and one aligned thumbnail survive; frames are dropped as they
are processed. `select_from_observations` is shared with the evaluation harness.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import quality as Q
from .gallery import Gallery, median_pairwise_cosine
from .stream import FrameObs, FrameProcessor

POSE_BINS = ("front", "left", "right", "up", "down")


@dataclass(frozen=True)
class EnrollConfig:
    n_select: int = 8               # templates kept (spec: 5-10)
    min_select: int = 5             # fewer usable frames -> ask to re-record
    min_consistency: float = 0.30   # median pairwise cosine of the kept set (same person)
    outlier_cos: float = 0.30       # a frame whose cosine to the clip's medoid is below -> dropped
                                    # (it would not even match this person at a tau-like level; farthest-
                                    # point selection would otherwise *prefer* such frames)
    yaw_bin: float = 0.15           # |yaw| above -> left/right bin
    pitch_bin: float = 0.08         # |pitch| above -> up/down bin
    gate: Q.QualityConfig = Q.ENROLL_GATE


class EnrollmentError(ValueError):
    """The clip cannot be used; the message is safe to show ("please re-record ...")."""


@dataclass
class EnrollReport:
    frames: int
    detected: int
    usable: int
    outliers: int
    bins: dict
    selected: int
    consistency: float


def pose_bin(q: Q.FaceQuality, cfg: EnrollConfig) -> str:
    if abs(q.yaw) >= cfg.yaw_bin and abs(q.yaw) / cfg.yaw_bin >= abs(q.pitch) / cfg.pitch_bin:
        return "left" if q.yaw < 0 else "right"     # image-left/right
    if abs(q.pitch) >= cfg.pitch_bin:
        return "down" if q.pitch > 0 else "up"
    return "front"


def farthest_point_select(embs: np.ndarray, seed_idx: list[int], n: int) -> list[int]:
    chosen = list(dict.fromkeys(seed_idx))[:n]
    if not chosen:
        chosen = [0]
    while len(chosen) < min(n, len(embs)):
        d = 1.0 - (embs @ embs[chosen].T).max(axis=1)     # distance to nearest chosen
        d[chosen] = -np.inf
        chosen.append(int(np.argmax(d)))
    return chosen


def select_from_observations(obs: list[FrameObs], cfg: EnrollConfig = EnrollConfig()):
    """-> (embeddings (k, D), index of the thumbnail frame in `obs`, EnrollReport).
    Raises EnrollmentError if the clip is unusable."""
    detected = [i for i, o in enumerate(obs) if o.quality is not None]
    usable = [i for i in detected if _usable(obs[i], cfg)]
    if len(usable) < cfg.min_select:
        raise EnrollmentError(f"only {len(usable)} clear frames (need {cfg.min_select}): "
                              "re-record in better light, face the camera, move slowly")
    E = np.stack([obs[i].emb for i in usable])
    sims = E @ E.T
    medoid = int(np.argmax(np.median(sims, axis=1)))   # most typical frame = the enrolling person
    keep = sims[medoid] >= cfg.outlier_cos
    n_out = int((~keep).sum())
    usable, E = [u for u, k in zip(usable, keep) if k], E[keep]
    if len(usable) < cfg.min_select:
        raise EnrollmentError("the clip seems to contain more than one person: re-record alone")

    qs = np.array([Q.score(obs[i].quality) for i in usable])
    bins = np.array([pose_bin(obs[i].quality, cfg) for i in usable])
    seed = []
    order = np.argsort(-qs)
    for b in POSE_BINS:                       # best frame of every pose bin, front first
        in_b = [j for j in order if bins[j] == b]
        if in_b:
            seed.append(int(in_b[0]))
    pick = farthest_point_select(E, seed, cfg.n_select)
    chosen = E[pick]
    cons = median_pairwise_cosine(chosen)
    if cons < cfg.min_consistency:
        raise EnrollmentError("the frames do not look like one person: re-record")
    report = EnrollReport(len(obs), len(detected), len(usable) + n_out, n_out,
                          {b: int((bins == b).sum()) for b in POSE_BINS}, len(pick), cons)
    return chosen, usable[pick[0]], report


def _usable(o: FrameObs, cfg: EnrollConfig) -> bool:
    return o.emb is not None and not Q.check(o.quality, cfg.gate)


def enroll_from_frames(frames, detector, embedder, gallery: Gallery, person_id: str, name: str,
                       relationship: str, cfg: EnrollConfig = EnrollConfig(), fps: float = 15.0):
    """frames: iterable of RGB uint8 frames from the enrollment clip (consumed once, not kept).
    Returns the EnrollReport; the profile is in `gallery`."""
    proc = FrameProcessor(detector, embedder, gate=cfg.gate, keep_crop=True)
    obs = []
    for i, f in enumerate(frames):
        o = proc(f, i / fps)
        if not _usable(o, cfg):
            o.crop = None                     # keep crops only of usable frames (thumbnail pool)
        obs.append(o)
    embs, thumb_i, report = select_from_observations(obs, cfg)
    thumb = obs[thumb_i].crop
    gallery.enroll(person_id, name, relationship, embs, thumbnail=thumb)
    del obs                                   # every other crop/embedding is dropped here
    return report
