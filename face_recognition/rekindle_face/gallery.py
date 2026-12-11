"""Gallery of enrolled people. Stores ONLY embeddings + metadata (no images)."""
from __future__ import annotations

import json
from dataclasses import dataclass, asdict
from datetime import datetime, timezone

import numpy as np

from .embed import l2_normalize


@dataclass
class Profile:
    id: str
    name: str
    relationship: str
    embeddings: np.ndarray      # (M, D), L2-normalized
    model_version: str
    consent_at: str
    thumbnail: np.ndarray | None = None   # one aligned face crop of the (consenting) person, for the UI


def median_pairwise_cosine(embs: np.ndarray) -> float:
    if len(embs) < 2:
        return 1.0
    sims = embs @ embs.T
    return float(np.median(sims[np.triu_indices(len(embs), k=1)]))


class Gallery:
    def __init__(self, model_version: str):
        self.model_version = model_version
        self._profiles: dict[str, Profile] = {}

    def enroll(self, person_id: str, name: str, relationship: str, embeddings: np.ndarray,
               min_consistency: float | None = None, thumbnail: np.ndarray | None = None) -> Profile:
        """min_consistency: reject if the median pairwise cosine among the person's
        templates is lower (a second person likely appeared in the enrollment video).
        Left off by default; tune it on real enrollment clips."""
        embs = l2_normalize(embeddings)
        if embs.ndim != 2 or len(embs) == 0:
            raise ValueError("need a (M, D) array of embeddings")
        if min_consistency is not None and median_pairwise_cosine(embs) < min_consistency:
            raise ValueError("enrollment embeddings are inconsistent; re-record")
        p = Profile(person_id, name, relationship, embs, self.model_version,
                    datetime.now(timezone.utc).isoformat(), thumbnail)
        self._profiles[person_id] = p
        return p

    def find_duplicate(self, embeddings: np.ndarray, tau: float, top_k: int = 2,
                       ignore: str | None = None) -> tuple[str, float] | None:
        """Is the person in these new templates already enrolled? -> (profile id, mean score) | None.

        Two profiles of one person score the same on every frame, so the margin rule would
        answer "unknown" for that person for ever. Check before adding and replace instead.
        A profile counts when at least half of the new templates reach `tau` against it; of
        several, the one with the highest mean score. `ignore`: a profile id to skip (the one
        being re-recorded)."""
        from .matcher import person_scores

        embs = l2_normalize(embeddings)
        ids = [i for i in self._profiles if i != ignore]
        if not ids or len(embs) == 0:
            return None
        scores = person_scores(embs, [self._profiles[i].embeddings for i in ids], top_k)   # (M, P)
        agree = (scores >= tau).sum(axis=0) * 2 >= len(embs)
        if not agree.any():
            return None
        mean = np.where(agree, scores.mean(axis=0), -np.inf)
        j = int(np.argmax(mean))
        return ids[j], float(mean[j])

    def delete(self, person_id: str) -> bool:
        return self._profiles.pop(person_id, None) is not None

    def ids(self) -> list[str]:
        return list(self._profiles)

    def templates(self) -> list[np.ndarray]:
        return [p.embeddings for p in self._profiles.values()]

    def profile(self, person_id: str) -> Profile:
        return self._profiles[person_id]

    def save(self, path: str) -> None:
        meta = [{k: v for k, v in asdict(p).items() if k not in ("embeddings", "thumbnail")}
                for p in self._profiles.values()]
        arrays = {f"emb_{p.id}": p.embeddings for p in self._profiles.values()}
        arrays.update({f"thumb_{p.id}": p.thumbnail for p in self._profiles.values()
                       if p.thumbnail is not None})
        np.savez_compressed(path, meta=np.array(json.dumps(
            {"model_version": self.model_version, "profiles": meta})), **arrays)

    @classmethod
    def load(cls, path: str) -> "Gallery":
        with np.load(path, allow_pickle=False) as z:
            meta = json.loads(str(z["meta"]))
            g = cls(meta["model_version"])
            for m in meta["profiles"]:
                thumb = z[f"thumb_{m['id']}"] if f"thumb_{m['id']}" in z.files else None
                g._profiles[m["id"]] = Profile(embeddings=z[f"emb_{m['id']}"], thumbnail=thumb, **m)
        return g
