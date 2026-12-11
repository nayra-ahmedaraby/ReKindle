"""Glue: images -> crops -> embeddings, and gallery enrollment from reference images."""
from __future__ import annotations

import numpy as np

from .detect import FaceDetector
from .embed import Embedder
from .gallery import Gallery


def embed_images(images: list[np.ndarray] | np.ndarray, detector: FaceDetector,
                 embedder: Embedder, batch_size: int = 64):
    """Returns (embeddings (K, D), detected_mask (N,)). Images with no detected
    face are skipped (in the product: no result shown, which is never a false match).
    Crops live in memory only for one batch, then are dropped."""
    mask = np.zeros(len(images), dtype=bool)
    chunks, buf = [], []

    def flush():
        if buf:
            chunks.append(embedder.embed(np.stack(buf)))
            buf.clear()

    for i, img in enumerate(images):
        crop = detector.crop(img)
        if crop is None:
            continue
        mask[i] = True
        buf.append(crop)
        if len(buf) >= batch_size:
            flush()
    flush()
    dim = getattr(embedder, "dim", 512)
    return (np.concatenate(chunks) if chunks else np.zeros((0, dim), np.float32)), mask


def enroll_from_images(gallery: Gallery, person_id: str, name: str, relationship: str,
                       images, detector: FaceDetector, embedder: Embedder,
                       min_consistency: float | None = None):
    embs, _ = embed_images(images, detector, embedder)
    if len(embs) == 0:
        raise ValueError("no faces detected in reference images")
    return gallery.enroll(person_id, name, relationship, embs, min_consistency)
