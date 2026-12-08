"""Stage 2 plumbing tests with a fake detector/embedder (no weights): quality, tracking,
smoothing, video enrollment, harness metrics, and privacy (no pixels kept or written).
    python -m pytest -q tests/test_stage2.py"""
import os, sys, tempfile
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from rekindle_face import quality as Q
from rekindle_face import video_eval as ve
from rekindle_face.align import ARCFACE_4PT
from rekindle_face.detect import Detection
from rekindle_face.enroll_video import EnrollConfig, EnrollmentError, enroll_from_frames, select_from_observations
from rekindle_face.gallery import Gallery
from rekindle_face.matcher import MatchConfig
from rekindle_face.stream import (FrameObs, FrameProcessor, PrimaryFaceTracker, Recognizer, SmoothConfig,
                                  TrackDecider)
from rekindle_face.video import MotionConfig, synth_sequence

D = 32
PALETTE = np.array([[200, 60, 60], [60, 200, 60], [60, 60, 200], [200, 200, 60], [60, 200, 200], [200, 60, 200]])


def person_image(i, size=250):
    img = np.zeros((size, size, 3), np.uint8)
    img[60:200, 60:190] = PALETTE[i]                     # the "face"
    return img


class FakeDetector:
    def detect(self, img):
        if img[60:200, 60:190].mean() < 5:
            return None
        lm = ARCFACE_4PT * 1.2 + np.array([58.0, 60.0])
        return Detection(np.array([60.0, 60.0, 190.0, 200.0]), lm, 0.9)


class FakeEmbedder:
    dim = D

    def embed(self, crops):
        out = []
        for c in crops:
            i = int(np.argmin(((PALETTE - c[40:80, 40:72].reshape(-1, 3).mean(0)) ** 2).sum(1)))
            e = np.random.default_rng(i).normal(size=D) * 0.15
            e[i] += 1.0
            out.append(e / np.linalg.norm(e))
        return np.array(out, np.float32)


def _gallery(ids):
    g = Gallery("fake")
    emb = FakeEmbedder()
    for i in ids:
        g.enroll(str(i), f"name{i}", "friend", emb.embed(np.stack([np.full((112, 112, 3), PALETTE[i], np.uint8)] * 3)))
    return g


def _obs(i, t=0.0):
    q = Q.FaceQuality(120, 100, 120, 0.0, 0.0, 0.0, 0.9)
    e = FakeEmbedder().embed(np.full((1, 112, 112, 3), PALETTE[i], np.uint8))[0]
    return FrameObs(t, np.array([60, 60, 190, 200], np.float32), q, e)


def test_quality_measures():
    rng = np.random.default_rng(0)
    sharp = rng.integers(0, 255, (112, 112, 3)).astype(np.uint8)
    flat = np.full((112, 112, 3), 120, np.uint8)
    assert Q.laplacian_variance(sharp[..., 0]) > 100 * (Q.laplacian_variance(flat[..., 0]) + 1)
    yaw, pitch, roll = Q.pose_from_landmarks(ARCFACE_4PT)
    assert abs(yaw) < 0.01 and abs(roll) < 0.5 and abs(pitch) < 0.05
    turned = ARCFACE_4PT.copy(); turned[2, 0] += 12             # nose to the image-right
    assert Q.pose_from_landmarks(turned)[0] > 0.3
    q = Q.FaceQuality(20, 3, 10, 0.9, 0.5, 40, 0.2)
    strict = Q.QualityConfig(40, 15, 35, 225, 0.45, 0.2, 30, 0.5)
    assert set(Q.check(q, strict)) == {"small", "blurry", "dark", "yaw", "pitch", "roll", "low_conf"}
    assert Q.check(Q.FaceQuality(100, 50, 240, 0, 0, 0, 0.9), strict) == ("bright",)
    assert set(Q.check(q, Q.QualityConfig())) == {"small", "yaw", "pitch", "roll", "low_conf"}  # calibrated default
    assert Q.check(q, Q.NO_GATE) == ()


def test_tracker_and_vote_smoothing():
    tr = PrimaryFaceTracker(max_gap=2, min_iou=0.3)
    b = np.array([0, 0, 100, 100.0])
    a = tr.update(b); assert tr.update(b + 5) == a                  # same face
    assert tr.update(b + 200) != a                                  # jump -> new track
    tr.update(None); tr.update(None); tr.update(None)
    assert tr.update(b) is not None
    g = _gallery([0, 1])
    dec = TrackDecider(g, MatchConfig(0.5, 0.05), SmoothConfig(5, 3), Q.NO_GATE)
    states = [dec.step(_obs(0)).state for _ in range(4)]
    assert states[:2] == ["pending", "pending"] and states[2] == "known"
    d = dec.step(_obs(0)); assert d.name == "name0" and d.relationship == "friend"
    dec.reset()                                                     # unregistered person: never named
    assert all(dec.step(_obs(3)).state != "known" for _ in range(10))
    dec.reset()                                                     # 2 votes each: no name
    seq = [_obs(0), _obs(1), _obs(0), _obs(1), _obs(3)]
    assert all(dec.step(o).state != "known" for o in seq)
    dec = TrackDecider(g, MatchConfig(0.5, 0.05), SmoothConfig(5, 3, "best_k", 3), Q.NO_GATE)
    assert [dec.step(_obs(1)).state for _ in range(3)][-1] == "known"


def test_video_enrollment_and_privacy():
    rng = np.random.default_rng(1)
    frames = list(synth_sequence(person_image(2), rng, MotionConfig(n_frames=12)))
    frames += list(synth_sequence(person_image(4), rng, MotionConfig(n_frames=2)))  # someone walks in
    g = Gallery("fake")
    cfg = EnrollConfig(n_select=6, min_select=4, gate=Q.NO_GATE)
    rep = enroll_from_frames(frames, FakeDetector(), FakeEmbedder(), g, "p2", "Sam", "son", cfg)
    p = g.profile("p2")
    assert rep.outliers == 2 and len(p.embeddings) == 6 and p.thumbnail.shape == (112, 112, 3)
    assert (p.embeddings @ p.embeddings.T).min() > 0.8              # only person 2 kept
    with tempfile.TemporaryDirectory() as d:                        # thumbnail persisted + deleted with profile
        g.save(os.path.join(d, "g.npz")); g2 = Gallery.load(os.path.join(d, "g.npz"))
        assert g2.profile("p2").thumbnail.shape == (112, 112, 3)
        assert g2.delete("p2") and not g2.ids()
    with np.testing.assert_raises(EnrollmentError):
        select_from_observations([FrameObs(0.0)] * 10, cfg)        # no faces at all


def test_live_recognizer_keeps_no_pixels():
    proc = FrameProcessor(FakeDetector(), FakeEmbedder(), Q.NO_GATE)
    rec = Recognizer(proc, TrackDecider(_gallery([0, 1]), MatchConfig(0.5, 0.05), SmoothConfig(), Q.NO_GATE))
    for k, f in enumerate(synth_sequence(person_image(1), np.random.default_rng(0), MotionConfig(n_frames=6))):
        d, ms = rec.process(f, k / 10)
        assert ms["total"] > 0
        for v in vars(d).values():
            assert not (isinstance(v, np.ndarray) and v.ndim >= 2), "decision carries pixels"
    assert d.state == "known" and d.name == "name1"
    o = proc(person_image(1)); assert o.crop is None                # crops only with keep_crop
    o = proc(np.zeros((250, 250, 3), np.uint8)); assert o.box is None and o.emb is None


def test_harness_metrics_and_cache_contents():
    n_id, per = 6, 8
    images = np.stack([person_image(i) for i in range(n_id) for _ in range(per)])
    labels = np.repeat(np.arange(n_id), per)
    s2 = ve.Stage2Config(n_frames=8, tracks_per_id=2, enroll_images=3, enroll_frames_per_image=3,
                         trials=4, gallery_size=2)
    plan = ve.make_plan(labels, np.arange(n_id), s2)
    with tempfile.TemporaryDirectory() as d:
        enroll = ve.build_cache(os.path.join(d, "e.npz"), images, plan, FakeDetector(), FakeEmbedder(), s2, "enroll", log=None)
        probe = ve.build_cache(os.path.join(d, "p.npz"), images, plan, FakeDetector(), FakeEmbedder(), s2, "probe", log=None)
        with np.load(os.path.join(d, "p.npz")) as z:                # only numbers, no images
            assert set(z.files) == {"emb", "has_emb", "q", "box", "ms", "ident", "img"}
            assert z["emb"].ndim == 3 and z["emb"].shape[-1] == D
    templates, rep = ve.enrollment_templates(enroll, EnrollConfig(n_select=5, min_select=3, gate=Q.NO_GATE))
    assert rep.ok.all()
    df = ve.run_tracks(ve.unpack(probe), probe["ident"], templates, MatchConfig(0.5, 0.05),
                       SmoothConfig(5, 3), Q.NO_GATE, s2)
    s = ve.summarize(df)
    assert s["track_ident"] == 1.0 and s["track_fm_all"] == 0.0 and s["unknown_rate"] == 1.0
    assert 0 < s["t_name_p50"] <= 0.5 and s["named_within_2s"] == 1.0
    assert abs(s["reg_share"] - 2 / 6) < 1e-9
    ci = ve.bootstrap_ci(df, n_boot=20)
    assert ci.shape == (2, 3)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print(name, "ok")
