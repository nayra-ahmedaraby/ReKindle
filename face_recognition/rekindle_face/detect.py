"""Face detection + cropping.

Stage 1 uses MTCNN (facenet-pytorch) because it is a one-line install and works
on LFW out of the box. The browser will use MediaPipe/BlazeFace; the interface
(`image RGB uint8 -> crop RGB uint8 | None`) is the same, so Stage 2 can swap in
a MediaPipe detector without touching the rest of the pipeline.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Protocol

import numpy as np


@dataclass
class Detection:
    box: np.ndarray        # (4,) x0, y0, x1, y1 in pixels
    landmarks: np.ndarray  # (5, 2) [eyeL, eyeR, nose, mouthL, mouthR] or (4, 2) with mouth centre
    score: float


def canonical_5pt(points: np.ndarray) -> np.ndarray:
    """Ensure image-left eye / mouth corner come first (guards against swapped sides)."""
    p = np.asarray(points, np.float64).copy()
    if p[0, 0] > p[1, 0]:
        p[[0, 1]] = p[[1, 0]]
    if p[3, 0] > p[4, 0]:
        p[[3, 4]] = p[[4, 3]]
    return p


class FaceDetector(Protocol):
    def crop(self, image_rgb: np.ndarray) -> Optional[np.ndarray]:
        """Return the largest face as a (S, S, 3) uint8 RGB crop, or None."""


class MTCNNDetector:
    def __init__(self, image_size: int = 160, margin: int = 14, device: str | None = None):
        import torch
        from facenet_pytorch import MTCNN

        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        # post_process=False -> raw 0..255 pixels; the embedder owns normalization.
        self._mtcnn = MTCNN(
            image_size=image_size,
            margin=margin,
            post_process=False,
            select_largest=True,
            keep_all=False,
            device=self.device,
        )

    def detect(self, image_rgb: np.ndarray) -> Optional[Detection]:
        """Largest face with MTCNN's 5 landmarks (needed for ArcFace alignment)."""
        from PIL import Image

        boxes, probs, points = self._mtcnn.detect(Image.fromarray(image_rgb), landmarks=True)
        if boxes is None or len(boxes) == 0:
            return None
        i = int(np.argmax((boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1])))
        return Detection(np.asarray(boxes[i], np.float64), canonical_5pt(points[i]), float(probs[i]))

    def crop(self, image_rgb: np.ndarray) -> Optional[np.ndarray]:
        from PIL import Image

        out = self._mtcnn(Image.fromarray(image_rgb))
        if out is None:
            return None
        return out.permute(1, 2, 0).clamp(0, 255).byte().cpu().numpy()


class MediaPipeDetector:
    """BlazeFace via MediaPipe Tasks: the same detector family the browser will run.

    NOT exercised in the development sandbox (no network): run `--detector mediapipe` on your
    machine and check clean-LFW accuracy first. `pip install mediapipe` and download
    https://storage.googleapis.com/mediapipe-models/face_detector/blaze_face_short_range/float16/1/blaze_face_short_range.tflite

    Crops a square around the box (expanded by `margin`) and resizes to image_size. This is NOT
    identical to MTCNN's crop, so rebuild the clean embeddings with the same detector
    (run_stage1.py --detector mediapipe) instead of mixing the two.
    """

    def __init__(self, model_path: str = "blaze_face_short_range.tflite", image_size: int = 160,
                 margin: float = 0.25, min_confidence: float = 0.5, refine: bool = False,
                 refine_scale: float = 2.5, center_fallback: tuple = ()):
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision

        opts = vision.FaceDetectorOptions(
            base_options=mp_python.BaseOptions(model_asset_path=model_path),
            min_detection_confidence=min_confidence)
        self._det = vision.FaceDetector.create_from_options(opts)
        self.size, self.margin = image_size, margin
        # refine: BlazeFace (short range) sees the whole frame at 128x128, so a face that is small
        # in a wide camera frame gets coarse landmarks. Re-detect on a square crop of
        # refine_scale x the first box (face ~40% of the crop, as in LFW) and keep those landmarks.
        self.refine, self.refine_scale = refine, refine_scale
        # center_fallback: when the whole frame gives no face, retry on centred square crops of
        # these fractions of the short side (1.0 = the central square, 0.5 = half of it; a crop is
        # skipped if it equals the frame or is under 240 px). A face ~100 px wide in a 1280x720
        # frame is ~10 px at the model's 128 px input and is missed; the central square doubles it.
        self.center_fallback = tuple(center_fallback)
        # Close explicitly before interpreter teardown: MediaPipe's own __del__ runs after its
        # modules are gone, raises, and leaves the process hanging at exit.
        import atexit
        atexit.register(self.close)

    def close(self):
        if getattr(self, "_det", None) is not None:
            self._det.close()
            self._det = None

    def _best(self, image_rgb):
        import mediapipe as mp

        res = self._det.detect(mp.Image(image_format=mp.ImageFormat.SRGB,
                                        data=np.ascontiguousarray(image_rgb)))
        if not res.detections:
            return None
        return max(res.detections, key=lambda d: d.bounding_box.width * d.bounding_box.height)

    def detect(self, image_rgb: np.ndarray) -> Optional[Detection]:
        """BlazeFace gives eyes, nose tip, mouth centre (+ ear points): a 4-point landmark set.
        Eyes are ordered by x so the image-left eye comes first whatever the model's naming."""
        det = self._detect_once(image_rgb)
        h, w = image_rgb.shape[:2]
        if det is None:
            for frac in self.center_fallback:
                side = int(min(h, w) * frac)
                if (side == h and side == w) or side < 240:
                    continue
                x0, y0 = (w - side) // 2, (h - side) // 2
                d = self._detect_once(np.ascontiguousarray(image_rgb[y0:y0 + side, x0:x0 + side]))
                if d is not None:
                    off = np.array([x0, y0], np.float64)
                    det = Detection(d.box + np.tile(off, 2), d.landmarks + off, d.score)
                    break
        if det is None or not self.refine:
            return det
        bw, bh = det.box[2] - det.box[0], det.box[3] - det.box[1]
        side = _round_half_up(max(bw, bh) * self.refine_scale)
        if side >= 0.9 * min(h, w):                 # face already large in the frame: nothing to gain
            return det
        cx, cy = (det.box[0] + det.box[2]) / 2, (det.box[1] + det.box[3]) / 2
        x0, y0 = _round_half_up(cx - side / 2), _round_half_up(cy - side / 2)
        crop = np.zeros((side, side, 3), np.uint8)  # zero-pad where the square leaves the frame
        sx0, sy0, sx1, sy1 = max(x0, 0), max(y0, 0), min(x0 + side, w), min(y0 + side, h)
        crop[sy0 - y0:sy1 - y0, sx0 - x0:sx1 - x0] = image_rgb[sy0:sy1, sx0:sx1]
        d2 = self._detect_once(crop)
        if d2 is None:
            return det
        off = np.array([x0, y0], np.float64)
        return Detection(d2.box + np.tile(off, 2), d2.landmarks + off, d2.score)

    def _detect_once(self, image_rgb: np.ndarray) -> Optional[Detection]:
        d = self._best(image_rgb)
        if d is None:
            return None
        h, w = image_rgb.shape[:2]
        kp = np.array([[k.x * w, k.y * h] for k in d.keypoints[:4]], np.float64)  # eyeA, eyeB, nose, mouth
        if kp[0, 0] > kp[1, 0]:
            kp[[0, 1]] = kp[[1, 0]]
        b = d.bounding_box
        box = np.array([b.origin_x, b.origin_y, b.origin_x + b.width, b.origin_y + b.height], np.float64)
        return Detection(box, kp, float(d.categories[0].score))

    def crop(self, image_rgb: np.ndarray) -> Optional[np.ndarray]:
        from PIL import Image

        d = self._best(image_rgb)
        if d is None:
            return None
        b = d.bounding_box
        cx, cy = b.origin_x + b.width / 2, b.origin_y + b.height / 2
        half = max(b.width, b.height) * (1 + self.margin) / 2
        box = tuple(int(round(v)) for v in (cx - half, cy - half, cx + half, cy + half))
        return np.asarray(Image.fromarray(image_rgb).crop(box).resize((self.size, self.size), Image.BILINEAR))


def get_detector(name: str = "mtcnn", **kw) -> FaceDetector:
    if name == "mtcnn":
        return MTCNNDetector(**kw)
    if name == "mediapipe":
        return MediaPipeDetector(**kw)
    if name == "mediapipe_refine":
        return MediaPipeDetector(refine=True, center_fallback=(1.0, 0.5), **kw)
    raise ValueError(f"unknown detector {name!r}")


def _round_half_up(v: float) -> int:
    """Same rounding as JavaScript's Math.round (Python's round() is half-to-even)."""
    return int(np.floor(v + 0.5))


class AlignedDetector:
    """Wraps any detector exposing `detect() -> Detection` so that `crop()` returns the
    landmark-aligned (size x size) crop that ArcFace-style embedders expect."""

    def __init__(self, base, size: int = 112):
        if not hasattr(base, "detect"):
            raise TypeError("base detector must expose detect() returning landmarks")
        self.base, self.size = base, size

    def crop(self, image_rgb: np.ndarray) -> Optional[np.ndarray]:
        from .align import align_face

        det = self.base.detect(image_rgb)
        return None if det is None else align_face(image_rgb, det.landmarks, self.size)
