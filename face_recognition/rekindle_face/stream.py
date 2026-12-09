"""Live recognition path for a camera stream: frame -> detect -> align -> quality -> embed ->
match -> per-track smoothing -> what the overlay shows.

Privacy: frames and crops live only inside `FrameProcessor.__call__`. A `FrameObs` keeps no
pixels; its embedding stays in memory for the current track only and is never written anywhere
by this module. The evaluation harness (video_eval.py) is the only place embeddings are cached,
and only for the public benchmark data.

The split into FrameProcessor (expensive, per frame) and TrackDecider (cheap, stateful) lets the
harness cache observations once and replay the *same* decision code under many settings.
"""
from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from . import quality as Q
from .align import align_face
from .embed import l2_normalize
from .matcher import UNKNOWN, MatchConfig, match


# ----------------------------------------------------------------------------- per frame
@dataclass
class FrameObs:
    t: float                                   # seconds (stream time)
    box: Optional[np.ndarray] = None           # (4,) primary face box, None = no face
    quality: Optional[Q.FaceQuality] = None
    emb: Optional[np.ndarray] = None           # (D,) L2-normalized; None if not embedded
    ms: dict = field(default_factory=dict)     # detect / align / embed / total processing time
    crop: Optional[np.ndarray] = None          # aligned crop: ONLY when keep_crop=True (enrollment thumbnail)


class FrameProcessor:
    """detector: exposes detect(frame) -> Detection | None (largest face).
    embedder: exposes embed((N, 112, 112, 3) uint8) -> (N, D).
    gate: frames failing it are not embedded (saves compute) unless embed_rejected=True
    (evaluation only: lets the harness replay other gate settings without re-embedding)."""

    def __init__(self, detector, embedder, gate: Q.QualityConfig = Q.QualityConfig(),
                 align_size: int = 112, embed_rejected: bool = False, keep_crop: bool = False):
        self.detector, self.embedder, self.gate = detector, embedder, gate
        self.size, self.embed_rejected, self.keep_crop = align_size, embed_rejected, keep_crop

    def __call__(self, frame_rgb: np.ndarray, t: float = 0.0) -> FrameObs:
        t0 = time.perf_counter()
        det = self.detector.detect(frame_rgb)
        t1 = time.perf_counter()
        if det is None:
            return FrameObs(t, ms=dict(detect=(t1 - t0) * 1e3, align=0.0, embed=0.0, total=(t1 - t0) * 1e3))
        crop = align_face(frame_rgb, det.landmarks, self.size)
        q = Q.assess(crop, det.box, det.landmarks, det.score)
        t2 = time.perf_counter()
        emb = None
        if self.embed_rejected or not Q.check(q, self.gate):
            emb = self.embedder.embed(crop[None])[0]
        t3 = time.perf_counter()
        ms = dict(detect=(t1 - t0) * 1e3, align=(t2 - t1) * 1e3, embed=(t3 - t2) * 1e3, total=(t3 - t0) * 1e3)
        return FrameObs(t, np.asarray(det.box, np.float32), q, emb, ms, crop if self.keep_crop else None)


# ----------------------------------------------------------------------------- tracking
def iou(a: np.ndarray, b: np.ndarray) -> float:
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x1 - x0) * max(0.0, y1 - y0)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return float(inter / union) if union > 0 else 0.0


class PrimaryFaceTracker:
    """One track for the main face in view. A new track starts when the face is lost for more
    than `max_gap` frames or jumps (IoU < min_iou) - i.e. probably a different person - so the
    vote never mixes two people."""

    def __init__(self, max_gap: int = 3, min_iou: float = 0.3):
        self.max_gap, self.min_iou = max_gap, min_iou
        self._id, self._last, self._gap, self._next = None, None, 0, 0

    def update(self, box: Optional[np.ndarray]) -> Optional[int]:
        if box is None:
            self._gap += 1
            if self._gap > self.max_gap:
                self._id, self._last = None, None
            return None
        if self._id is None or iou(box, self._last) < self.min_iou:
            self._id, self._next = self._next, self._next + 1
        self._last, self._gap = box, 0
        return self._id


# ----------------------------------------------------------------------------- decisions
@dataclass(frozen=True)
class SmoothConfig:
    window: int = 5           # last N frames of the track
    min_agree: int = 3        # a name is shown only if >= this many of them gave that name
    mode: str = "vote"        # "vote": per-frame matches vote | "best_k": match the mean of the
    best_k: int = 3           #   best_k highest-quality usable embeddings in the window


@dataclass(frozen=True)
class Decision:
    state: str                    # "no_face" | "pending" | "unsure" | "known"
    label: Optional[str]          # profile id when state == "known"
    name: Optional[str]
    relationship: Optional[str]
    confidence: float             # mean score of the frames supporting the shown name (or best score)
    frame_label: Optional[str]    # raw single-frame match (None if the frame was not usable)
    track_id: Optional[int]
    quality_reasons: tuple = ()


class TrackDecider:
    """Stateful: feed FrameObs in stream order. `gate` is re-checked here, so a replay can try
    stricter gates than the processor used (never looser: un-embedded frames stay unusable)."""

    def __init__(self, gallery, match_cfg: MatchConfig, smooth: SmoothConfig = SmoothConfig(),
                 gate: Q.QualityConfig = Q.QualityConfig(), tracker: PrimaryFaceTracker | None = None):
        self.gallery, self.match_cfg, self.smooth, self.gate = gallery, match_cfg, smooth, gate
        self.tracker = tracker or PrimaryFaceTracker()
        self._track, self._win = None, deque(maxlen=smooth.window)

    def reset(self):
        self.tracker = PrimaryFaceTracker(self.tracker.max_gap, self.tracker.min_iou)
        self._track, self._win = None, deque(maxlen=self.smooth.window)

    def step(self, obs: FrameObs) -> Decision:
        tid = self.tracker.update(obs.box)
        if tid is None:
            return Decision("no_face", None, None, None, 0.0, None, None)
        if tid != self._track:
            self._track, self._win = tid, deque(maxlen=self.smooth.window)
        reasons = Q.check(obs.quality, self.gate) if obs.quality is not None else ("no_quality",)
        frame_label, entry = None, None
        if not reasons and obs.emb is not None:
            r = match(obs.emb, self.gallery, self.match_cfg)
            frame_label = r.label
            entry = (r.label, r.score, Q.score(obs.quality), obs.emb)
        self._win.append(entry)
        usable = [e for e in self._win if e is not None]
        if self.smooth.mode == "best_k":
            return self._decide_best_k(usable, frame_label, tid, reasons)
        return self._decide_vote(usable, frame_label, tid, reasons)

    def _named(self, label, conf, frame_label, tid, reasons) -> Decision:
        p = self.gallery.profile(label)
        return Decision("known", label, p.name, p.relationship, conf, frame_label, tid, reasons)

    def _decide_vote(self, usable, frame_label, tid, reasons) -> Decision:
        counts: dict[str, list[float]] = {}
        for lab, s, _, _ in usable:
            if lab != UNKNOWN:
                counts.setdefault(lab, []).append(s)
        if counts:
            lab, scores = max(counts.items(), key=lambda kv: len(kv[1]))
            if len(scores) >= self.smooth.min_agree:
                return self._named(lab, float(np.mean(scores)), frame_label, tid, reasons)
        best = max((s for _, s, _, _ in usable), default=0.0)
        state = "pending" if len(usable) < self.smooth.min_agree else "unsure"
        return Decision(state, None, None, None, float(best), frame_label, tid, reasons)

    def _decide_best_k(self, usable, frame_label, tid, reasons) -> Decision:
        if len(usable) < self.smooth.min_agree:
            return Decision("pending", None, None, None, 0.0, frame_label, tid, reasons)
        top = sorted(usable, key=lambda e: e[2], reverse=True)[: self.smooth.best_k]
        agg = l2_normalize(np.mean([e[3] for e in top], axis=0)[None])[0]
        r = match(agg, self.gallery, self.match_cfg)
        if r.label != UNKNOWN:
            return self._named(r.label, r.score, frame_label, tid, reasons)
        return Decision("unsure", None, None, None, r.score, frame_label, tid, reasons)


class Recognizer:
    """What the app runs per camera frame. Returns only the decision + timings, never pixels."""

    def __init__(self, processor: FrameProcessor, decider: TrackDecider):
        self.processor, self.decider = processor, decider

    def process(self, frame_rgb: np.ndarray, t: float) -> tuple[Decision, dict]:
        obs = self.processor(frame_rgb, t)
        t0 = time.perf_counter()
        d = self.decider.step(obs)
        ms = dict(obs.ms, decide=(time.perf_counter() - t0) * 1e3)
        ms["total"] = ms.get("total", 0.0) + ms["decide"]
        del obs                                   # embedding dropped with the observation
        return d, ms
