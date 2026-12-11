"""Per-frame face quality: cheap checks that decide whether a frame is worth embedding.

All measurements are taken on the landmark-aligned crop (or the landmarks themselves), so
they are comparable across face sizes. Nothing here keeps pixels.

  face_px     detector box width in frame pixels (too small -> too little detail)
  sharpness   variance of the Laplacian on the aligned grey crop (low -> blurred)
  brightness  mean grey level of the aligned crop (too dark / blown out)
  yaw, pitch  pose proxies from landmarks, ~0 for a frontal face (see `pose_from_landmarks`)
  roll_deg    in-plane rotation of the eye line
  det_score   detector confidence
"""
from __future__ import annotations

from dataclasses import astuple, dataclass, fields

import numpy as np

# Frontal reference for the pitch proxy: (nose_y - eye_y) / (mouth_y - eye_y) on the ArcFace template.
_PITCH_REF = (71.7366 - 51.6) / (92.285 - 51.6)


@dataclass(frozen=True)
class FaceQuality:
    face_px: float
    sharpness: float
    brightness: float
    yaw: float
    pitch: float
    roll_deg: float
    det_score: float

    def as_array(self) -> np.ndarray:
        return np.array(astuple(self), np.float32)

    @classmethod
    def from_array(cls, a) -> "FaceQuality":
        return cls(*(float(x) for x in a))


QUALITY_FIELDS = tuple(f.name for f in fields(FaceQuality))


@dataclass(frozen=True)
class QualityConfig:
    """Thresholds for using a frame for recognition. `None` disables a check.

    Calibrated on Stage 2 VAL (MobileFaceNet + BlazeFace, 2026-12-08): blurred and dark frames
    were still 96-99% correct with no wrong names (the matcher already fails safe on them), so
    sharpness/brightness are not gated; detector confidence was the one measure that predicted
    errors (0.5-0.6: 27% correct, 1.1% wrong; >0.8: 99.4% correct, 0.01% wrong).
    Pose limits are loose safety bounds: LFW has no real head turns. Re-check on real clips."""
    min_face_px: float | None = 40.0
    min_sharpness: float | None = None
    min_brightness: float | None = None
    max_brightness: float | None = None
    max_abs_yaw: float | None = 0.6
    max_abs_pitch: float | None = 0.3
    max_abs_roll_deg: float | None = 30.0
    min_det_score: float | None = 0.7


NO_GATE = QualityConfig(*([None] * len(fields(QualityConfig))))

# Enrollment wants pose variety (front/left/right/up/down) but still sharp, well-lit frames.
ENROLL_GATE = QualityConfig(min_face_px=60.0, min_sharpness=20.0, min_brightness=50.0,
                            max_brightness=215.0, max_abs_yaw=0.8, max_abs_pitch=0.3,
                            max_abs_roll_deg=30.0, min_det_score=0.6)


def laplacian_variance(gray: np.ndarray) -> float:
    g = gray.astype(np.float32)
    lap = g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:] - 4 * g[1:-1, 1:-1]
    return float(lap.var())


def pose_from_landmarks(landmarks: np.ndarray) -> tuple[float, float, float]:
    """(yaw, pitch, roll_deg) from 4 points [eyeL, eyeR, nose, mouth] or 5 [.., mouthL, mouthR].

    yaw   = horizontal nose offset from the eye midpoint / inter-ocular distance (after undoing roll)
    pitch = vertical nose position between eye line and mouth, minus its frontal value
    Proxies, not angles: good for gating and binning, not for geometry."""
    p = np.asarray(landmarks, np.float64)
    eye_l, eye_r, nose = p[0], p[1], p[2]
    mouth = p[3:5].mean(axis=0) if len(p) >= 5 else p[3]
    d = eye_r - eye_l
    iod = float(np.hypot(*d)) or 1.0
    roll = float(np.degrees(np.arctan2(d[1], d[0])))
    c, s = np.cos(np.radians(-roll)), np.sin(np.radians(-roll))
    R = np.array([[c, -s], [s, c]])
    mid = (eye_l + eye_r) / 2
    n, m = R @ (nose - mid), R @ (mouth - mid)
    yaw = float(n[0] / iod)
    pitch = float(n[1] / m[1] - _PITCH_REF) if m[1] > 1e-6 else 0.0
    return yaw, pitch, roll


def assess(aligned_crop: np.ndarray, box: np.ndarray, landmarks: np.ndarray, det_score: float) -> FaceQuality:
    gray = aligned_crop.astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32)
    inner = gray[16:-16, 16:-16]                        # face interior, less background
    yaw, pitch, roll = pose_from_landmarks(landmarks)
    return FaceQuality(face_px=float(box[2] - box[0]), sharpness=laplacian_variance(inner),
                       brightness=float(inner.mean()), yaw=yaw, pitch=pitch, roll_deg=roll,
                       det_score=float(det_score))


def check(q: FaceQuality, cfg: QualityConfig) -> tuple[str, ...]:
    """Reasons the frame fails the gate (empty tuple = usable)."""
    r = []
    if cfg.min_face_px is not None and q.face_px < cfg.min_face_px:
        r.append("small")
    if cfg.min_sharpness is not None and q.sharpness < cfg.min_sharpness:
        r.append("blurry")
    if cfg.min_brightness is not None and q.brightness < cfg.min_brightness:
        r.append("dark")
    if cfg.max_brightness is not None and q.brightness > cfg.max_brightness:
        r.append("bright")
    if cfg.max_abs_yaw is not None and abs(q.yaw) > cfg.max_abs_yaw:
        r.append("yaw")
    if cfg.max_abs_pitch is not None and abs(q.pitch) > cfg.max_abs_pitch:
        r.append("pitch")
    if cfg.max_abs_roll_deg is not None and abs(q.roll_deg) > cfg.max_abs_roll_deg:
        r.append("roll")
    if cfg.min_det_score is not None and q.det_score < cfg.min_det_score:
        r.append("low_conf")
    return tuple(r)


def score(q: FaceQuality) -> float:
    """Single number for ranking frames (higher = better): sharp and frontal."""
    return float(np.log1p(max(q.sharpness, 0.0)) - 2.0 * abs(q.yaw) - 3.0 * abs(q.pitch))
