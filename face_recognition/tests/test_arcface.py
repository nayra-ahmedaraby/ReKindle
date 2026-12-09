"""ArcFace plumbing tests: alignment geometry, embedder pre/post-processing with a fake ONNX
session, config naming. No weights needed: python tests/test_arcface.py"""
import os, sys
from types import SimpleNamespace
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from rekindle_face import align, config
from rekindle_face.detect import AlignedDetector, Detection, canonical_5pt
from rekindle_face.embed import ArcFaceEmbedder
from rekindle_face.pipeline import embed_images


def _transform(pts, angle_deg, scale, shift):
    a = np.deg2rad(angle_deg)
    R = scale * np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])
    return pts @ R.T + shift


def _dots(shape, pts, sigma=2.5):
    yy, xx = np.mgrid[0:shape[0], 0:shape[1]]
    img = np.zeros(shape, np.float32)
    for x, y in pts:
        img = np.maximum(img, 255 * np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * sigma ** 2)))
    return np.repeat(img[:, :, None], 3, axis=2).astype(np.uint8)


def test_similarity_recovery_and_warp():
    for tmpl in (align.ARCFACE_5PT, align.ARCFACE_4PT):
        lm = _transform(tmpl, 23, 0.8, np.array([60.0, 40.0]))        # where the face "is" in the image
        M = align.estimate_similarity(lm, tmpl)
        assert np.abs(lm @ M[:, :2].T + M[:, 2] - tmpl).max() < 1e-6   # exact recovery, no reflection
        img = _dots((250, 250), lm)
        out = align.align_face(img, lm)
        assert out.shape == (112, 112, 3) and out.dtype == np.uint8
        for x, y in tmpl:                                               # dots land on the template
            assert out[int(round(y)), int(round(x)), 0] > 180, (x, y)
        assert out[5, 5, 0] < 20                                        # and nowhere else
    # noisy landmarks: still close
    lm = _transform(align.ARCFACE_5PT, -15, 1.3, np.array([30.0, 20.0])) + np.random.default_rng(0).normal(0, 0.5, (5, 2))
    M = align.estimate_similarity(lm, align.ARCFACE_5PT)
    assert np.abs(lm @ M[:, :2].T + M[:, 2] - align.ARCFACE_5PT).max() < 2.0


def test_canonical_5pt():
    p = align.ARCFACE_5PT.copy()
    swapped = p[[1, 0, 2, 4, 3]]
    assert np.allclose(canonical_5pt(swapped), p)


class FakeSession:
    def __init__(self, fixed=False, d=8):
        self.fixed, self.d, self.calls = fixed, d, []
    def get_inputs(self):
        return [SimpleNamespace(name="data", shape=[1 if self.fixed else "None", 3, 112, 112])]
    def get_outputs(self):
        return [SimpleNamespace(shape=["None", self.d])]
    def run(self, _, feed):
        x = feed["data"]; self.calls.append(x)
        return [x.reshape(len(x), -1)[:, :self.d].copy()]


def test_arcface_embedder():
    crops = np.zeros((3, 112, 112, 3), np.uint8)
    crops[..., 0], crops[..., 1], crops[..., 2] = 255, 0, 127
    crops = crops + np.arange(112, dtype=np.uint8)[None, None, :, None] * 0  # keep constants
    s = FakeSession()
    e = ArcFaceEmbedder(session=s)
    out = e.embed(crops)
    x = s.calls[0]
    assert x.shape == (3, 3, 112, 112) and x.dtype == np.float32              # NCHW
    assert np.allclose(x[:, 0], 1.0) and np.allclose(x[:, 1], -1.0) and abs(x[0, 2, 0, 0] - (127 - 127.5) / 127.5) < 1e-6
    assert out.shape == (3, 8) and np.allclose(np.linalg.norm(out, axis=1), 1.0, atol=1e-5)
    # batch-1-only export: called once per image, same result
    sf = FakeSession(fixed=True)
    assert np.allclose(ArcFaceEmbedder(session=sf).embed(crops), out) and len(sf.calls) == 3
    # flip TTA is flip-invariant
    ramp = np.tile(np.arange(112, dtype=np.uint8) * 2, (112, 1))[None, :, :, None].repeat(3, axis=3)
    ef = ArcFaceEmbedder(session=FakeSession(), flip_tta=True)
    assert np.allclose(ef.embed(ramp), ef.embed(ramp[:, :, ::-1]), atol=1e-5)
    assert not np.allclose(e.embed(ramp), e.embed(ramp[:, :, ::-1]), atol=1e-3)  # plain embedding is not
    # wrong crop size gives an actionable error
    try:
        e.embed(np.zeros((1, 160, 160, 3), np.uint8)); assert False
    except ValueError as ex:
        assert "AlignedDetector" in str(ex)
    assert e.embed(np.zeros((0, 112, 112, 3), np.uint8)).shape == (0, 8)


def test_aligned_detector_pipeline():
    class Base:
        def detect(self, img):
            if img.mean() < 5:
                return None
            lm = _transform(align.ARCFACE_5PT, 10, 0.9, np.array([50.0, 30.0]))
            return Detection(np.array([0, 0, 1, 1.0]), lm, 0.99)
    imgs = [np.full((250, 250, 3), 120, np.uint8), np.zeros((250, 250, 3), np.uint8), np.full((250, 250, 3), 200, np.uint8)]
    embs, mask = embed_images(imgs, AlignedDetector(Base()), ArcFaceEmbedder(session=FakeSession()))
    assert list(mask) == [True, False, True] and embs.shape == (2, 8)


def test_config_naming():
    assert config.run_tag({}) == "" and config.embedding_cache_path({}) == "lfw_embeddings.npz"
    assert config.threshold_path({"model": "vggface2", "detector": "mtcnn"}) == "threshold.json"
    assert config.stress_cache_tag({"model": "vggface2", "flip": False}) == "vggface2False"   # unchanged -> user's cache reused
    a = {"embedder": "arcface", "model": "arcface-w600k_r50", "flip": True, "detector": "mediapipe"}
    assert config.run_tag(a) == "_arcface-w600k_r50_flip_mediapipe"
    assert config.run_tag({"model": "casia-webface"}) == "_casia-webface"   # no longer collides with vggface2 cache


if __name__ == "__main__":
    test_similarity_recovery_and_warp(); test_canonical_5pt(); test_arcface_embedder()
    test_aligned_detector_pipeline(); test_config_naming(); print("OK3")
