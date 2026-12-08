"""Build (detector, embedder) from a run config so every script wires models identically."""
from __future__ import annotations

from .config import normalize
from .detect import AlignedDetector, get_detector


def build_pipeline(cfg: dict):
    c = normalize(cfg)
    detector = get_detector(c["detector"])
    if c["embedder"] == "facenet":
        from .embed import FaceNetEmbedder
        return detector, FaceNetEmbedder(c["model"], flip_tta=c["flip"])
    if c["embedder"] == "arcface":
        from .embed import ArcFaceEmbedder
        if not c["arcface_path"]:
            raise ValueError("arcface needs arcface_path (an .onnx file)")
        return AlignedDetector(detector, 112), ArcFaceEmbedder(c["arcface_path"], flip_tta=c["flip"])
    raise ValueError(f"unknown embedder {c['embedder']!r}")
