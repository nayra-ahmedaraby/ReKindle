"""Open-set evaluation + threshold sweep.

Protocol
  * identities are split into validation / test; tune (tau, delta) on validation only
  * each trial simulates a real gallery: K enrolled people with n_enroll images each
  * registered probes   = held-out images of enrolled people
  * unregistered probes = images of people NOT in that gallery
  * every probe is scored with matcher.person_scores (same code as the live matcher)

Metric definitions (per probe, per frame; per-track numbers come in Stage 2):
  ident        registered probes shown with the correct name / registered probes
  fm_all       probes shown a WRONG name / all probes   (registered-wrong + unregistered-accepted)
  fm_shown     wrong names / names shown at all         (stricter, precision-style view)
  unknown_rate unregistered probes reported unknown / unregistered probes
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .matcher import accept_mask, best_and_margin, person_scores

TARGETS = dict(ident=0.90, fm_all=0.02, unknown_rate=0.95)
# Conservative operating-point requirement (targets with slack):
SLACK = dict(ident=0.92, fm_all=0.01, unknown_rate=0.97)


@dataclass
class ProbeTable:
    s1: np.ndarray          # best per-person score
    margin: np.ndarray      # best - runner-up
    registered: np.ndarray  # bool
    correct: np.ndarray     # bool: top-1 person is the true person (False for unregistered)
    identity: np.ndarray    # true identity label (for identity-level bootstrap)

    def take(self, idx: np.ndarray) -> "ProbeTable":
        return ProbeTable(*(getattr(self, f)[idx] for f in
                            ("s1", "margin", "registered", "correct", "identity")))

    def __len__(self):
        return len(self.s1)


def split_identities(labels: np.ndarray, val_frac: float = 0.4, seed: int = 0):
    ids = np.unique(labels)
    rng = np.random.default_rng(seed)
    rng.shuffle(ids)
    n_val = int(round(len(ids) * val_frac))
    return ids[:n_val], ids[n_val:]


def build_probe_table(embs: np.ndarray, labels: np.ndarray, ids: np.ndarray, n_trials: int = 200,
                      k_range=(3, 15), n_enroll: int = 5, max_probes_per_id: int = 10,
                      seed: int = 0, probe_embs: np.ndarray | None = None,
                      aug_embs: list | None = None, n_aug_per_type: int = 2) -> ProbeTable:
    """probe_embs: optional (N, D) embeddings aligned index-by-index with `embs`, used for
    PROBES only (e.g. embeddings of degraded copies of the same images). Templates always
    come from `embs`. All-zero rows (face not detected) score 0 and are never accepted.

    aug_embs: optional list of (N, D) arrays aligned with `embs` (e.g. embeddings of the same
    images with synthetic sunglasses / a mask). For each enrolled person, the first
    `n_aug_per_type` enrollment images also contribute their augmented embedding from each
    array, so templates per person = n_enroll + n_aug_per_type * len(aug_embs). Held-out
    probes are never augmented copies of enrollment images. No extra RNG draws, so trial
    structure is identical with and without augmentation."""
    rng = np.random.default_rng(seed)
    probe_src = embs if probe_embs is None else probe_embs
    by_id = {i: np.flatnonzero(labels == i) for i in ids}
    eligible = [i for i in ids if len(by_id[i]) >= n_enroll + 2]  # need >=2 held-out probes
    if len(eligible) <= k_range[0]:
        raise ValueError(f"only {len(eligible)} identities have >= {n_enroll + 2} images; "
                         f"cannot enroll K={k_range[0]} with unregistered people left over")
    parts = []
    for _ in range(n_trials):
        k = int(rng.integers(k_range[0], min(k_range[1], len(eligible) - 1) + 1))
        enrolled = rng.choice(eligible, size=k, replace=False)
        others = np.setdiff1d(ids, enrolled)

        templates, reg_idx, reg_true = [], [], []
        for pos, i in enumerate(enrolled):
            idx = rng.permutation(by_id[i])
            enr = idx[:n_enroll]
            tpl = [embs[enr]]
            for a in aug_embs or ():
                x = a[enr[:n_aug_per_type]]
                tpl.append(x[np.linalg.norm(x, axis=1) > 0])   # drop undetected
            templates.append(np.concatenate(tpl))
            held = idx[n_enroll:n_enroll + max_probes_per_id]
            reg_idx.append(held)
            reg_true.append(np.full(len(held), pos))
        unreg_idx = np.concatenate([rng.permutation(by_id[i])[:max_probes_per_id] for i in others])

        reg_idx, reg_true = np.concatenate(reg_idx), np.concatenate(reg_true)
        probe_idx = np.concatenate([reg_idx, unreg_idx])
        best, s1, margin = best_and_margin(person_scores(probe_src[probe_idx], templates))
        registered = np.r_[np.ones(len(reg_idx), bool), np.zeros(len(unreg_idx), bool)]
        correct = np.r_[best[:len(reg_idx)] == reg_true, np.zeros(len(unreg_idx), bool)]
        parts.append(ProbeTable(s1, margin, registered, correct, labels[probe_idx]))

    return ProbeTable(*(np.concatenate([getattr(p, f) for p in parts]) for f in
                        ("s1", "margin", "registered", "correct", "identity")))


def concat_tables(tables: list[ProbeTable]) -> ProbeTable:
    return ProbeTable(*(np.concatenate([getattr(t, f) for t in tables]) for f in
                        ("s1", "margin", "registered", "correct", "identity")))


def metrics(tbl: ProbeTable, tau: float, delta: float) -> dict:
    acc = accept_mask(tbl.s1, tbl.margin, tau, delta)
    reg = tbl.registered
    wrong = acc & ~tbl.correct
    return dict(
        tau=tau, delta=delta,
        ident=float((acc & tbl.correct)[reg].mean()),
        reg_wrong_name=float(wrong[reg].mean()),
        reg_unknown=float((~acc)[reg].mean()),
        unreg_accepted=float(acc[~reg].mean()),
        unknown_rate=float((~acc)[~reg].mean()),
        fm_all=float(wrong.mean()),
        fm_shown=float(wrong.sum() / max(acc.sum(), 1)),
    )


def sweep(tbl: ProbeTable, taus=None, deltas=(0.0, 0.02, 0.05, 0.08, 0.12)) -> pd.DataFrame:
    taus = np.round(np.arange(0.05, 0.95, 0.01), 2) if taus is None else taus
    return pd.DataFrame([metrics(tbl, t, d) for d in deltas for t in taus])


def pick_threshold(df: pd.DataFrame, req: dict = SLACK, ident_tol: float = 0.0) -> tuple[pd.Series, bool]:
    """Among rows meeting `req`, keep those whose identification is within `ident_tol` of the
    best feasible identification, then take the lowest false-match (ties -> higher ident,
    then higher tau). ident_tol=0 reproduces "max identification". A small tol (e.g. 0.005)
    avoids picking the edge of a flat identification plateau where false matches are highest.
    If none qualifies, return the row with the smallest total shortfall and flag feasible=False."""
    ok = df[(df.ident >= req["ident"]) & (df.fm_all <= req["fm_all"])
            & (df.unknown_rate >= req["unknown_rate"])]
    if len(ok):
        ok = ok[ok.ident >= ok.ident.max() - ident_tol - 1e-12]
        return ok.sort_values(["fm_all", "ident", "tau"], ascending=[True, False, False]).iloc[0], True
    short = (np.maximum(0, req["ident"] - df.ident) + np.maximum(0, df.fm_all - req["fm_all"])
             + np.maximum(0, req["unknown_rate"] - df.unknown_rate))
    return df.loc[short.idxmin()], False


def meets_targets(row, targets: dict = TARGETS) -> dict:
    return dict(ident=row["ident"] >= targets["ident"], fm_all=row["fm_all"] < targets["fm_all"],
                unknown_rate=row["unknown_rate"] >= targets["unknown_rate"])


def bootstrap_ci(tbl: ProbeTable, tau: float, delta: float, n_boot: int = 300, seed: int = 0):
    """95% CI resampling IDENTITIES (not probes), so correlated images of one person
    don't make the interval look tighter than it is."""
    rng = np.random.default_rng(seed)
    ids = np.unique(tbl.identity)
    groups = {i: np.flatnonzero(tbl.identity == i) for i in ids}
    rows = []
    for _ in range(n_boot):
        pick = rng.choice(ids, size=len(ids), replace=True)
        rows.append(metrics(tbl.take(np.concatenate([groups[i] for i in pick])), tau, delta))
    return pd.DataFrame(rows)[["ident", "fm_all", "unknown_rate"]].quantile([0.025, 0.975])


def verification_report(embs: np.ndarray, labels: np.ndarray, n_pairs: int = 20000, seed: int = 0) -> dict:
    """Classic pair verification (genuine vs impostor cosine) for a model sanity check.
    LFW is near-saturated; this only tells you the embedder isn't broken."""
    from sklearn.metrics import roc_auc_score, roc_curve

    rng = np.random.default_rng(seed)
    by_id = {i: np.flatnonzero(labels == i) for i in np.unique(labels)}
    multi = [i for i, v in by_id.items() if len(v) >= 2]
    gen = np.array([rng.choice(by_id[rng.choice(multi)], 2, replace=False) for _ in range(n_pairs)])
    imp = []
    while len(imp) < n_pairs:
        a, b = rng.integers(0, len(labels), 2)
        if labels[a] != labels[b]:
            imp.append((a, b))
    imp = np.array(imp)
    s = np.r_[(embs[gen[:, 0]] * embs[gen[:, 1]]).sum(1), (embs[imp[:, 0]] * embs[imp[:, 1]]).sum(1)]
    y = np.r_[np.ones(n_pairs), np.zeros(n_pairs)]
    fpr, tpr, thr = roc_curve(y, s)
    out = dict(auc=float(roc_auc_score(y, s)), genuine_mean=float(s[y == 1].mean()),
               impostor_mean=float(s[y == 0].mean()))
    for far in (1e-2, 1e-3):
        out[f"tar@far={far:g}"] = float(tpr[np.searchsorted(fpr, far, side="right") - 1])
    return out
