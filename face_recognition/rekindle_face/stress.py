"""Stress tests: how much slack does the chosen operating point (tau, delta) really have?

Design
  * Degradations are applied to PROBE images only, at the full-frame level BEFORE
    detection, so detector failures are part of the measurement. Enrollment templates
    stay clean (video enrollment is guided; see `sweep_enrollment` for fewer/odd templates).
  * Trials use the same seeds in every condition, so conditions are paired comparisons.
  * A probe whose face is not detected is "no result": never a false match, but it counts
    against identification (registered) or as correctly unknown (unregistered).
  * Two views per condition:
      fixed    -> the (tau, delta) picked on CLEAN validation data (what ships)
      retuned  -> re-picked on degraded validation data (best case if thresholds could adapt;
                  the device can't know the condition, so treat as an optimistic ceiling)
    If "retuned" recovers the targets but "fixed" doesn't, thresholds/quality gating can help;
    if neither does, that's the case for fine-tuning with matching augmentations.
"""
from __future__ import annotations

import io
import os
from typing import Callable

import numpy as np
import pandas as pd
from PIL import Image, ImageFilter

from . import evaluate as ev
from .pipeline import embed_images

Degrade = Callable[[np.ndarray, np.random.Generator], np.ndarray]
FACE_BOX = (70, 195, 78, 172)  # rows r0:r1, cols c0:c1 of the face in 250x250 funneled LFW
_BILINEAR = getattr(Image, "Resampling", Image).BILINEAR


# ----------------------------------------------------------------------------- degradations
def blur(sigma: float) -> Degrade:
    def f(img, rng):
        return np.asarray(Image.fromarray(img).filter(ImageFilter.GaussianBlur(sigma)))
    return f


def low_light(gain: float, noise: float) -> Degrade:
    """Dim the image (no auto-exposure compensation) and add sensor noise."""
    def f(img, rng):
        x = img.astype(np.float32) * gain + rng.normal(0, noise, img.shape)
        return np.clip(np.rint(x), 0, 255).astype(np.uint8)
    return f


def jpeg(quality: int) -> Degrade:
    def f(img, rng):
        buf = io.BytesIO()
        Image.fromarray(img).save(buf, "JPEG", quality=quality)
        buf.seek(0)
        return np.asarray(Image.open(buf).convert("RGB"))
    return f


def low_res(scale: float) -> Degrade:
    """Down- then up-sample: a small / distant face from a low-resolution camera."""
    def f(img, rng):
        h, w = img.shape[:2]
        s = max(8, int(round(h * scale)))
        small = Image.fromarray(img).resize((s, s), _BILINEAR)
        return np.asarray(small.resize((w, h), _BILINEAR))
    return f


def face_band(top_frac: float, bottom_frac: float, color) -> Degrade:
    """Opaque band across the face box (sunglasses: eyes; mask: lower face)."""
    r0, r1, c0, c1 = FACE_BOX
    h = r1 - r0

    def f(img, rng):
        out = img.copy()
        out[r0 + int(top_frac * h): r0 + int(bottom_frac * h), c0:c1] = color
        return out
    return f


def random_patch(area_frac: float) -> Degrade:
    """Gray rectangle covering `area_frac` of the face box at a random position."""
    r0, r1, c0, c1 = FACE_BOX
    bh, bw = r1 - r0, c1 - c0

    def f(img, rng):
        area, aspect = area_frac * bh * bw, rng.uniform(0.6, 1.6)
        h = int(min(bh, np.sqrt(area * aspect)))
        w = int(min(bw, area / max(h, 1)))
        y, x = r0 + rng.integers(0, bh - h + 1), c0 + rng.integers(0, bw - w + 1)
        out = img.copy()
        out[y:y + h, x:x + w] = 128
        return out
    return f


def chain(*fns: Degrade) -> Degrade:
    def f(img, rng):
        for fn in fns:
            img = fn(img, rng)
        return img
    return f


CONDITIONS: dict[str, Degrade] = {
    "blur_s1": blur(1.0), "blur_s2": blur(2.0), "blur_s3": blur(3.0),
    "dark_mild": low_light(0.5, 3), "dark_mid": low_light(0.25, 6), "dark_severe": low_light(0.12, 10),
    "jpeg_q30": jpeg(30), "jpeg_q15": jpeg(15), "jpeg_q5": jpeg(5),
    "lowres_0.5": low_res(0.5), "lowres_0.3": low_res(0.3), "lowres_0.2": low_res(0.2),
    "sunglasses": face_band(0.28, 0.50, (15, 15, 15)),
    "mask": face_band(0.55, 1.0, (200, 205, 215)),
    "patch_25pct": random_patch(0.25),
    # held-out occluder styles (never used for enrollment augmentation in occlusion.py)
    "sunglasses_b": face_band(0.22, 0.44, (70, 55, 40)),
    "mask_b": face_band(0.50, 1.0, (245, 245, 245)),
    "glasses_cam": chain(low_res(0.4), blur(1.0), low_light(0.5, 4), jpeg(25)),  # composite
}
QUICK = ["blur_s2", "dark_mid", "jpeg_q15", "lowres_0.3", "sunglasses", "mask", "patch_25pct", "glasses_cam"]


# ----------------------------------------------------------------------------- embedding
class _LazyDegraded:
    """Yields degraded images one at a time (never holds all copies in memory)."""

    def __init__(self, images, idx, fn, seed):
        self.images, self.idx, self.fn, self.seed = images, idx, fn, seed

    def __len__(self):
        return len(self.idx)

    def __iter__(self):
        for j, i in enumerate(self.idx):
            yield self.fn(self.images[i], np.random.default_rng([self.seed, int(i)]))


def subset_indices(labels: np.ndarray, max_per_id: int, seed: int = 0) -> np.ndarray:
    """Up to max_per_id images per identity (keeps cost down, limits dominant identities)."""
    rng = np.random.default_rng(seed)
    keep = [rng.permutation(np.flatnonzero(labels == i))[:max_per_id] for i in np.unique(labels)]
    return np.sort(np.concatenate(keep))


def embed_degraded(images, idx, fn, detector, embedder, seed=0):
    """-> (embs (n, D) with all-zero rows where no face was found, detected mask (n,))."""
    got, mask = embed_images(_LazyDegraded(images, idx, fn, seed), detector, embedder)
    out = np.zeros((len(idx), got.shape[1]), np.float32)
    out[mask] = got
    return out, mask


def cached_condition_embeddings(images, sub, name, fn, detector, embedder, seed, max_per_id,
                                cache_dir=None, cache_tag="model"):
    """Embeddings of subset images under one degradation (cached on disk; embeddings only)."""
    path = os.path.join(cache_dir, f"{cache_tag}_{max_per_id}_{seed}_{name}.npz") if cache_dir else None
    if path and os.path.exists(path):
        z = np.load(path, allow_pickle=False)
        return z["embs"], z["det"]
    e, det = embed_degraded(images, sub, fn, detector, embedder, seed)
    if path:
        os.makedirs(cache_dir, exist_ok=True)
        np.savez_compressed(path, embs=e, det=det)
    return e, det


# ----------------------------------------------------------------------------- evaluation
def evaluate_conditions(images, labels, clean_embs, detector, embedder, tau, delta, conditions,
                        *, max_per_id=15, n_trials=100, n_enroll=5, seed=0, val_frac=0.4,
                        cache_dir: str | None = None, cache_tag: str = "model",
                        ident_tol: float = 0.0) -> pd.DataFrame:
    """images/labels/clean_embs are aligned (same order). conditions: {name: Degrade}."""
    sub = subset_indices(labels, max_per_id, seed)
    lab, e0 = labels[sub], clean_embs[sub]
    val_ids, test_ids = ev.split_identities(labels, val_frac, seed)
    rows = []
    for name, fn in [("clean", None)] + list(conditions.items()):
        if fn is None:
            e, det = e0, np.ones(len(sub), bool)
        else:
            e, det = cached_condition_embeddings(images, sub, name, fn, detector, embedder, seed,
                                                 max_per_id, cache_dir, cache_tag)
        kw = dict(n_trials=n_trials, n_enroll=n_enroll, probe_embs=e)
        val = ev.build_probe_table(e0, lab, val_ids, seed=seed + 1, **kw)
        test = ev.build_probe_table(e0, lab, test_ids, seed=seed + 2, **kw)
        fixed = ev.metrics(test, tau, delta)
        rt, _ = ev.pick_threshold(ev.sweep(val), ident_tol=ident_tol)
        re_ = ev.metrics(test, float(rt.tau), float(rt.delta))
        rows.append(dict(
            condition=name, det_fail=1 - det.mean(),
            ident=fixed["ident"], fm_all=fixed["fm_all"], unknown_rate=fixed["unknown_rate"],
            reg_unknown=fixed["reg_unknown"], reg_wrong_name=fixed["reg_wrong_name"],
            meets=all(ev.meets_targets(fixed).values()),
            re_tau=float(rt.tau), re_delta=float(rt.delta), re_ident=re_["ident"],
            re_fm_all=re_["fm_all"], re_unknown_rate=re_["unknown_rate"],
            re_meets=all(ev.meets_targets(re_).values())))
        print(f"  {name:12s} det_fail={rows[-1]['det_fail']:.3f} ident={fixed['ident']:.3f} "
              f"fm_all={fixed['fm_all']:.4f} unk={fixed['unknown_rate']:.3f}", flush=True)
    return pd.DataFrame(rows)


# ----------------------------------------------------------------------------- no re-embedding needed
def _run(embs, labels, ids, tau, delta, n_trials, seed, **kw):
    t = ev.build_probe_table(embs, labels, ids, n_trials=n_trials, seed=seed, **kw)
    return ev.metrics(t, tau, delta)


def sweep_enrollment(embs, labels, test_ids, tau, delta, sizes=(1, 3, 5, 8, 10), n_trials=100, seed=0):
    """Fixed (tau, delta); vary templates per person. Note eligibility shrinks as sizes grow."""
    rows = []
    for n in sizes:
        eligible = sum((labels == i).sum() >= n + 2 for i in test_ids)
        try:
            m = _run(embs, labels, test_ids, tau, delta, n_trials, seed + 2, n_enroll=n)
        except ValueError as e:
            print("  skip n_enroll", n, "-", e)
            continue
        rows.append(dict(n_enroll=n, eligible_ids=int(eligible), **{k: m[k] for k in
                    ("ident", "fm_all", "unknown_rate", "reg_unknown")}))
    return pd.DataFrame(rows)


def sweep_gallery(embs, labels, test_ids, tau, delta, ks=(1, 3, 5, 10, 15, 25), n_enroll=5,
                  n_trials=100, seed=0):
    """Fixed (tau, delta); vary how many people are enrolled."""
    rows = []
    n_elig = sum((labels == i).sum() >= n_enroll + 2 for i in test_ids)
    for k in ks:
        if k > n_elig - 1:
            continue
        m = _run(embs, labels, test_ids, tau, delta, n_trials, seed + 2, k_range=(k, k), n_enroll=n_enroll)
        rows.append(dict(gallery_size=k, **{x: m[x] for x in ("ident", "fm_all", "unknown_rate", "reg_unknown")}))
    return pd.DataFrame(rows)
