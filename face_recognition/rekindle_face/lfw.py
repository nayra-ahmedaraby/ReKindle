"""LFW loading via scikit-learn (downloads ~200 MB on first use)."""
from __future__ import annotations

import numpy as np


def load_lfw(min_faces_per_person: int = 10):
    """Returns images (N, 250, 250, 3) uint8 RGB, labels (N,) int, names (n_ids,).

    Full 250x250 frames are kept (not sklearn's tight default crop) so the
    detector does its own cropping, as it will on camera frames.
    Memory: ~810 MB transient for min_faces=10 (4324 images).
    """
    from sklearn.datasets import fetch_lfw_people

    d = fetch_lfw_people(min_faces_per_person=min_faces_per_person, color=True, resize=None,
                         slice_=(slice(0, 250), slice(0, 250)), funneled=True,
                         download_if_missing=True)
    imgs = d.images
    if imgs.max() <= 1.0 + 1e-6:        # sklearn rescales to [0, 1]
        imgs = imgs * 255.0
    return np.clip(imgs, 0, 255).astype(np.uint8), d.target.astype(int), d.target_names
