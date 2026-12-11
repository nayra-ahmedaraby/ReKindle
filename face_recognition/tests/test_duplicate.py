"""Enrolling someone who is already in the gallery (no model, no network):
python -m pytest -q tests/test_duplicate.py"""
import os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from rekindle_face.embed import l2_normalize
from rekindle_face.gallery import Gallery
from rekindle_face.matcher import MatchConfig, match

CFG = MatchConfig(tau=0.28, delta=0.05)
rng = np.random.default_rng(7)


def person(d=512):
    return l2_normalize(rng.normal(size=d))


def views(base, n=6, noise=0.03):
    """n embeddings of the same person (cosine roughly 0.6-0.9 with each other)."""
    return l2_normalize(base + noise * rng.normal(size=(n, len(base))))


def gallery_of(ahmed, sara):
    g = Gallery("synthetic")
    g.enroll("a1", "Ahmed", "son", views(ahmed))
    g.enroll("s1", "Sara", "daughter", views(sara))
    return g


def test_second_profile_of_the_same_person_makes_them_unknown():
    ahmed, sara = person(), person()
    g = gallery_of(ahmed, sara)
    assert match(views(ahmed, 1)[0], g, CFG).label == "a1"
    g.enroll("a2", "Ahmed", "son", views(ahmed))
    assert match(views(ahmed, 1)[0], g, CFG).reason == "low_margin"


def test_new_recording_of_an_enrolled_person_is_found():
    ahmed, sara = person(), person()
    g = gallery_of(ahmed, sara)
    found = g.find_duplicate(views(ahmed), CFG.tau)
    assert found is not None and found[0] == "a1" and found[1] >= CFG.tau
    assert g.find_duplicate(views(sara), CFG.tau)[0] == "s1"
    # re-recording a1 itself: skip it, and nobody else matches
    assert g.find_duplicate(views(ahmed), CFG.tau, ignore="a1") is None


def test_new_person_and_stray_frames_are_not_duplicates():
    ahmed, sara, stranger = person(), person(), person()
    g = gallery_of(ahmed, sara)
    assert g.find_duplicate(views(stranger), CFG.tau) is None
    assert Gallery("x").find_duplicate(views(ahmed), CFG.tau) is None
    mostly_new = np.concatenate([views(stranger, 5), views(ahmed, 1)])       # 1 of 6 looks like Ahmed
    assert g.find_duplicate(mostly_new, CFG.tau) is None
    mostly_ahmed = np.concatenate([views(ahmed, 4), views(stranger, 2)])     # 4 of 6
    assert g.find_duplicate(mostly_ahmed, CFG.tau)[0] == "a1"


def test_replacing_keeps_the_person_recognised():
    ahmed, sara = person(), person()
    g = gallery_of(ahmed, sara)
    dup_id, _ = g.find_duplicate(views(ahmed), CFG.tau)
    g.enroll(dup_id, "Ahmed", "son", views(ahmed))          # same id: replaced, not added
    assert g.ids() == ["a1", "s1"]
    assert match(views(ahmed, 1)[0], g, CFG).label == "a1"
