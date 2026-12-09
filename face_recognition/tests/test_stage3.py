"""Step 6 plumbing tests (fake detector/embedder, tiny synthetic mp4 clips): consent is
enforced, rotations/outcomes are right, caches hold no pixels, withdrawal deletes data.
    python -m pytest -q tests/test_stage3.py"""
import os, sys
import numpy as np
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_stage2 import FakeDetector, FakeEmbedder, person_image
from rekindle_face import real_data as rd
from rekindle_face import real_eval as re_
from rekindle_face import video_eval as ve
from rekindle_face.matcher import MatchConfig


def _write_clip(path, person, n=20, fps=10, blank_first=0):
    import cv2
    os.makedirs(os.path.dirname(path), exist_ok=True)
    w = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), fps, (250, 250))
    rng = np.random.default_rng(abs(hash(path)) % 2**32)
    for k in range(n):
        img = np.zeros((250, 250, 3), np.uint8) if k < blank_first else person_image(person)
        img = np.clip(img.astype(int) + rng.normal(0, 12, img.shape), 0, 255).astype(np.uint8)
        w.write(img[..., ::-1])
    w.release()


def _dataset(root):
    for pid, role in [("p0", "enroll"), ("p1", "enroll"), ("p2", "enroll"), ("s3", "stranger")]:
        rd.add_participant(root, pid, f"Name {pid}", "friend", role, "F-test")
    for i, pid in enumerate(["p0", "p1", "p2"]):
        _write_clip(rd.next_clip_path(root, pid, "enroll"), i, n=30)
    for i, pid in enumerate(["p0", "p1", "p2", "s3"]):
        _write_clip(rd.next_clip_path(root, pid, "clean"), i, blank_first=5)
        _write_clip(rd.next_clip_path(root, pid, "clean"), i)
    _write_clip(os.path.join(rd.clips_dir(root, "x9"), "clean_01.mp4"), 4)     # no consent at all


def _run(root, cache=True):
    clips = rd.discover_clips(root, log=lambda *_: None)
    det, emb = FakeDetector(), FakeEmbedder()
    cp = lambda r: os.path.join(rd.cache_dir(root, "fake", r.person_id), r.clip + ".npz") if cache else None
    enroll = {r.person_id: re_.clip_observations(r.path, det, emb, 10, 60, cp(r))
              for r in clips[clips.kind == "enroll"].itertuples()}
    probes = clips[clips.kind == "probe"]
    pobs = {f"{r.person_id}/{r.clip}": re_.clip_observations(r.path, det, emb, 10, 30, cp(r))
            for r in probes.itertuples()}
    templates, enr = re_.enroll_all(enroll)
    gate, smooth = ve.VARIANTS["vote3of5"]
    df = re_.run_clips(probes, pobs, templates, MatchConfig(tau=0.5, delta=0.05), smooth, gate)
    return clips, enr, df


def test_consent_and_layout(tmp_path):
    root = str(tmp_path)
    _dataset(root)
    clips = rd.discover_clips(root, log=lambda *_: None)
    assert "x9" not in set(clips.person_id)                       # never opened
    assert set(clips[clips.kind == "enroll"].person_id) == {"p0", "p1", "p2"}
    assert rd.parse_clip_name("sunglasses_02.MP4") == ("probe", "sunglasses")
    assert rd.parse_clip_name("notes.txt") is None
    assert os.path.basename(rd.next_clip_path(root, "p0", "clean")) == "clean_03.mp4"
    try:
        rd.add_participant(root, "Real Name", "x", "", "enroll", "F")
        assert False, "spaces in ids must be refused"
    except ValueError:
        pass


def test_rotations_and_outcomes(tmp_path):
    root = str(tmp_path)
    _dataset(root)
    _, enr, df = _run(root)
    assert enr.ok.all()
    assert sorted(df.held_out.unique()) == ["p0", "p1", "p2"]     # leave-one-out
    assert len(df) == 3 * 8
    reg, unreg = df[df.registered], df[~df.registered]
    assert (reg.outcome == "correct").all() and (unreg.outcome == "unknown").all()
    assert set(unreg.identity) == {"p0", "p1", "p2", "s3"}       # held-out person is a stranger once
    late = df[df.registered & (df.clip == "clean_01")].t_name   # face appears at frame 5: timed from there
    assert (late < 0.6).all()
    s = re_.summarize(df)
    assert s["track_ident"] == 1.0 and s["track_fm_all"] == 0.0 and s["n_people"] == 4


def test_cache_has_no_pixels_and_withdraw_deletes(tmp_path):
    root = str(tmp_path)
    _dataset(root)
    _run(root)
    files = [os.path.join(dp, f) for dp, _, fs in os.walk(os.path.join(root, "cache")) for f in fs]
    assert files
    for f in files:
        with np.load(f) as z:
            assert set(z.files) <= {"emb", "has_emb", "q", "box", "ms", "t", "stamp", "fps"}
            assert z["emb"].ndim == 3                              # (1, T, D) vectors, no images
    gone = rd.withdraw(root, "p1")
    assert any("clips" in g for g in gone) and any("cache" in g for g in gone)
    assert not os.path.exists(rd.clips_dir(root, "p1"))
    assert not os.path.exists(rd.cache_dir(root, "fake", "p1"))
    assert "p1" not in set(rd.active_participants(root).person_id)
    assert rd.read_register(root).set_index("person_id").loc["p1", "withdrawn"] != ""
    clips, enr, df = _run(root)
    assert "p1" not in set(df.identity)


def test_cache_invalidates_on_change(tmp_path):
    root = str(tmp_path)
    _dataset(root)
    _run(root)
    p = os.path.join(rd.clips_dir(root, "p0"), "clean_02.mp4")
    _write_clip(p, 1, n=12)                                       # re-recorded: now 12 frames of someone else
    os.utime(p, (1, 1))
    obs = re_.clip_observations(p, FakeDetector(), FakeEmbedder(), 10, 30,
                                os.path.join(rd.cache_dir(root, "fake", "p0"), "clean_02.npz"))
    assert len(obs) == 12
