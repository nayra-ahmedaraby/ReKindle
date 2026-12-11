"""Face profiles: checking and comparing embeddings.

The embeddings are made in the browser (MobileFaceNet). The server never sees a
picture it could make them from; it only checks what it is given and stores it.
The matching rule is the one the glasses use (face_recognition/web/js/matcher.js).
"""
import math
import struct

DIM = 512
MIN_EMBEDDINGS = 5
MAX_EMBEDDINGS = 8
THUMB_BYTES = 112 * 112 * 3


def unpack(data: bytes, dim: int = DIM) -> list[list[float]]:
    """count x dim little-endian float32 -> a list of vectors."""
    if not data or len(data) % (dim * 4):
        raise ValueError("embeddings must be whole 512-number vectors")
    flat = struct.unpack(f"<{len(data) // 4}f", data)
    return [list(flat[i:i + dim]) for i in range(0, len(flat), dim)]


def pack(vectors: list[list[float]]) -> bytes:
    return b"".join(struct.pack(f"<{len(v)}f", *v) for v in vectors)


def clean(vectors: list[list[float]]) -> list[list[float]]:
    """Refuses anything that is not a set of unit-length face embeddings; returns them normalised."""
    if not MIN_EMBEDDINGS <= len(vectors) <= MAX_EMBEDDINGS:
        raise ValueError(f"between {MIN_EMBEDDINGS} and {MAX_EMBEDDINGS} embeddings are needed")
    out = []
    for v in vectors:
        if len(v) != DIM or not all(math.isfinite(x) for x in v):
            raise ValueError("an embedding is not 512 finite numbers")
        norm = math.sqrt(sum(x * x for x in v))
        if not 0.9 <= norm <= 1.1:
            raise ValueError("an embedding is not normalised")
        out.append([x / norm for x in v])
    return out


def _dot(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def person_score(probe: list[float], templates: list[list[float]], top_k: int = 2) -> float:
    """Mean of the top-k similarities between one embedding and a person's templates."""
    sims = sorted((_dot(probe, t) for t in templates), reverse=True)[:top_k]
    return sum(sims) / len(sims)


def is_same_person(new: list[list[float]], templates: list[list[float]], tau: float) -> bool:
    """True when at least half of the new embeddings match this person's templates."""
    if not new or not templates:
        return False
    agree = sum(1 for e in new if person_score(e, templates) >= tau)
    return agree * 2 >= len(new)
