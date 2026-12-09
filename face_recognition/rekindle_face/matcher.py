"""Open-set cosine matching. This file is the single source of truth for the
decision rule: the evaluator calls the same functions the live matcher does."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

UNKNOWN = "unknown"


@dataclass(frozen=True)
class MatchConfig:
    tau: float = 0.5      # min per-person score to show a name
    delta: float = 0.05   # min gap between best and second-best *person*
    top_k: int = 2        # per-person score = mean of top-k template similarities


@dataclass(frozen=True)
class MatchResult:
    label: str            # profile id or "unknown"
    score: float          # best per-person score (cosine-scale)
    margin: float         # best - second best (inf if only one person enrolled)
    reason: str           # "ok" | "low_score" | "low_margin" | "empty_gallery"


def person_scores(probes: np.ndarray, templates: list[np.ndarray], top_k: int = 2) -> np.ndarray:
    """probes (N, D), templates: list of (M_i, D), all L2-normalized -> (N, P)."""
    out = np.empty((probes.shape[0], len(templates)), dtype=np.float32)
    for j, T in enumerate(templates):
        sims = probes @ T.T
        k = min(top_k, sims.shape[1])
        out[:, j] = np.partition(sims, -k, axis=1)[:, -k:].mean(axis=1)
    return out


def best_and_margin(scores: np.ndarray):
    """(N, P) -> best person index (N,), best score (N,), margin to runner-up (N,)."""
    n = scores.shape[0]
    order = np.argsort(-scores, axis=1)
    best = order[:, 0]
    s1 = scores[np.arange(n), best]
    if scores.shape[1] > 1:
        margin = s1 - scores[np.arange(n), order[:, 1]]
    else:
        margin = np.full(n, np.inf, dtype=np.float32)  # margin rule inactive for 1 person
    return best, s1, margin


def accept_mask(s1: np.ndarray, margin: np.ndarray, tau: float, delta: float) -> np.ndarray:
    """True where a name may be shown. Everything else must render 'I'm not sure'."""
    return (s1 >= tau) & (margin >= delta)


def match(probe: np.ndarray, gallery, cfg: MatchConfig = MatchConfig()) -> MatchResult:
    ids, templates = gallery.ids(), gallery.templates()
    if not ids:
        return MatchResult(UNKNOWN, float("-inf"), 0.0, "empty_gallery")
    scores = person_scores(probe[None, :], templates, cfg.top_k)
    best, s1, margin = best_and_margin(scores)
    s1, margin = float(s1[0]), float(margin[0])
    if s1 < cfg.tau:
        return MatchResult(UNKNOWN, s1, margin, "low_score")
    if margin < cfg.delta:
        return MatchResult(UNKNOWN, s1, margin, "low_margin")
    return MatchResult(ids[int(best[0])], s1, margin, "ok")
