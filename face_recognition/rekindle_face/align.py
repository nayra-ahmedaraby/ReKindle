"""Landmark-based face alignment for ArcFace-style models (112x112 input).

Pure numpy + PIL (no cv2/skimage). A least-squares similarity transform (rotation, uniform
scale, translation; Umeyama 1991) maps detected landmarks onto the standard ArcFace template.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

_BILINEAR = getattr(Image, "Resampling", Image).BILINEAR

# Standard ArcFace/InsightFace 112x112 template: eye(image-left), eye(image-right), nose,
# mouth corner (image-left), mouth corner (image-right).
ARCFACE_5PT = np.array([[38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366],
                        [41.5493, 92.3655], [70.7299, 92.2041]], dtype=np.float64)
# 4-point variant for detectors without mouth corners (e.g. BlazeFace): eyes, nose, mouth centre.
ARCFACE_4PT = np.vstack([ARCFACE_5PT[:3], ARCFACE_5PT[3:].mean(axis=0, keepdims=True)])


def template_for(n_points: int, size: int = 112) -> np.ndarray:
    base = {5: ARCFACE_5PT, 4: ARCFACE_4PT}.get(n_points)
    if base is None:
        raise ValueError(f"need 4 or 5 landmarks, got {n_points}")
    return base * (size / 112.0)


def estimate_similarity(src: np.ndarray, dst: np.ndarray) -> np.ndarray:
    """Least-squares 2x3 matrix M with dst ~= M @ [src; 1] (rotation + uniform scale + shift)."""
    src, dst = np.asarray(src, np.float64), np.asarray(dst, np.float64)
    n = len(src)
    mu_s, mu_d = src.mean(0), dst.mean(0)
    sc, dc = src - mu_s, dst - mu_d
    U, S, Vt = np.linalg.svd(dc.T @ sc / n)
    d = np.ones(2)
    if np.linalg.det(U) * np.linalg.det(Vt) < 0:
        d[-1] = -1
    R = U @ np.diag(d) @ Vt
    scale = float((S * d).sum() / ((sc ** 2).sum() / n))
    M = np.zeros((2, 3))
    M[:, :2] = scale * R
    M[:, 2] = mu_d - scale * R @ mu_s
    return M


def warp(image_rgb: np.ndarray, M: np.ndarray, size: int) -> np.ndarray:
    """Apply forward map M (src->dst) to produce a (size, size, 3) uint8 image."""
    A_inv = np.linalg.inv(M[:, :2])
    t_inv = -A_inv @ M[:, 2]
    coeffs = (A_inv[0, 0], A_inv[0, 1], t_inv[0], A_inv[1, 0], A_inv[1, 1], t_inv[1])
    out = Image.fromarray(image_rgb).transform((size, size), Image.AFFINE, coeffs, resample=_BILINEAR)
    return np.asarray(out)


def align_face(image_rgb: np.ndarray, landmarks: np.ndarray, size: int = 112) -> np.ndarray:
    """landmarks: (5, 2) or (4, 2) pixel coordinates in canonical order (see templates)."""
    landmarks = np.asarray(landmarks, np.float64)
    M = estimate_similarity(landmarks, template_for(len(landmarks), size))
    return warp(image_rgb, M, size)
