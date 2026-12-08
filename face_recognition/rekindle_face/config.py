"""Run configuration + file naming, so different embedder/detector setups never overwrite
or reuse each other's caches. The default setup (FaceNet vggface2, no flip, MTCNN) keeps the
original unsuffixed file names."""
from __future__ import annotations

DEFAULTS = dict(embedder="facenet", model="vggface2", flip=False, detector="mtcnn", arcface_path=None)


def normalize(cfg: dict) -> dict:
    return {**DEFAULTS, **cfg}


def run_tag(cfg: dict) -> str:
    c = normalize(cfg)
    return ("" if c["model"] == DEFAULTS["model"] else f"_{c['model']}") \
        + ("_flip" if c["flip"] else "") \
        + ("" if c["detector"] == DEFAULTS["detector"] else f"_{c['detector']}")


def embedding_cache_path(cfg: dict) -> str:
    return f"lfw_embeddings{run_tag(cfg)}.npz"


def threshold_path(cfg: dict) -> str:
    return f"threshold{run_tag(cfg)}.json"


def stress_cache_tag(cfg: dict) -> str:
    """Tag for stress_cache/ files; identical to the earlier scheme for FaceNet + MTCNN."""
    c = normalize(cfg)
    tag = c["model"] + str(c["flip"])
    return tag if c["detector"] == "mtcnn" else f"{tag}_{c['detector']}"
