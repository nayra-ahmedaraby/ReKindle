"""Frame sources for Stage 2.

`synth_sequence` turns one still photo into a short "camera" clip: hand-held drift, small
rotation and zoom, exposure flicker, sensor noise and occasional motion blur. A degradation
or occluder (stress.CONDITIONS) is applied to the photo first, so an occluder moves with the
face as it would in real video.
Limits (it is a proxy): the head never turns (one photo = one pose), lighting changes are
global, and consecutive frames are more alike than in real footage. Real clips (Step 6) go
through `read_video` with no other change to the pipeline.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterator, Optional

import numpy as np
from PIL import Image

_BILINEAR = getattr(Image, "Resampling", Image).BILINEAR


@dataclass(frozen=True)
class MotionConfig:
    n_frames: int = 20
    shift_step: float = 2.0       # px per frame (random walk), bounded by max_shift
    max_shift: float = 14.0
    rot_step: float = 0.8         # degrees per frame, bounded by max_rot
    max_rot: float = 6.0
    zoom_amp: float = 0.06        # slow zoom in/out (walking closer / away)
    gain_amp: float = 0.08        # exposure flicker
    noise_std: float = 2.0
    motion_blur_p: float = 0.15   # probability a frame is motion-blurred
    motion_blur_len: tuple = (5, 11)


def _affine(img: np.ndarray, dx: float, dy: float, rot_deg: float, zoom: float) -> np.ndarray:
    h, w = img.shape[:2]
    cx, cy = w / 2, h / 2
    a = np.radians(rot_deg)
    # inverse map (output -> input) for PIL: rotate/zoom about the centre, then shift
    c, s = np.cos(a) / zoom, np.sin(a) / zoom
    coeffs = (c, s, cx - c * (cx + dx) - s * (cy + dy), -s, c, cy + s * (cx + dx) - c * (cy + dy))
    return np.asarray(Image.fromarray(img).transform((w, h), Image.AFFINE, coeffs, resample=_BILINEAR))


def _motion_blur(img: np.ndarray, length: int, horizontal: bool) -> np.ndarray:
    axis = 1 if horizontal else 0
    acc = np.zeros(img.shape, np.float32)
    for k in range(length):
        acc += np.roll(img, k - length // 2, axis=axis)
    return (acc / length).astype(np.uint8)


def synth_sequence(image: np.ndarray, motion_rng: np.random.Generator, cfg: MotionConfig = MotionConfig(),
                   degrade: Optional[Callable] = None,
                   degrade_rng: Optional[np.random.Generator] = None) -> Iterator[np.ndarray]:
    """Yields cfg.n_frames RGB uint8 frames. Same motion_rng seed -> same camera motion, so
    conditions can be compared frame by frame."""
    base = degrade(image, degrade_rng if degrade_rng is not None else motion_rng) if degrade else image
    rng = motion_rng
    dx = dy = rot = 0.0
    phase, period = rng.uniform(0, 2 * np.pi), rng.uniform(20, 40)
    for t in range(cfg.n_frames):
        dx = float(np.clip(dx + rng.normal(0, cfg.shift_step), -cfg.max_shift, cfg.max_shift))
        dy = float(np.clip(dy + rng.normal(0, cfg.shift_step), -cfg.max_shift, cfg.max_shift))
        rot = float(np.clip(rot + rng.normal(0, cfg.rot_step), -cfg.max_rot, cfg.max_rot))
        zoom = 1.0 + cfg.zoom_amp * np.sin(phase + 2 * np.pi * t / period)
        f = _affine(base, dx, dy, rot, zoom).astype(np.float32)
        f = f * (1.0 + rng.uniform(-cfg.gain_amp, cfg.gain_amp)) + rng.normal(0, cfg.noise_std, f.shape)
        f = np.clip(np.rint(f), 0, 255).astype(np.uint8)
        if rng.random() < cfg.motion_blur_p:
            f = _motion_blur(f, int(rng.integers(*cfg.motion_blur_len)), bool(rng.random() < 0.7))
        yield f


def read_video(path: str, target_fps: float | None = 10.0, max_frames: int | None = None
               ) -> Iterator[tuple[float, np.ndarray]]:
    """Yields (t_seconds, RGB frame) from a video file, subsampled to ~target_fps.
    Frames are decoded one at a time and not kept."""
    import cv2

    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        raise IOError(f"cannot open {path}")
    src_fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    step = max(1, int(round(src_fps / target_fps))) if target_fps else 1
    i = n = 0
    try:
        while True:
            ok, bgr = cap.read()
            if not ok or (max_frames is not None and n >= max_frames):
                break
            if i % step == 0:
                yield i / src_fps, cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                n += 1
            i += 1
    finally:
        cap.release()
