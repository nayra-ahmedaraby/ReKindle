"""People, enrollment links and face profiles (remote enrollment)."""
import base64
import math
import random
import struct
from datetime import timedelta

import pytest

from app import clock
from app.config import settings
from app.models import EnrollInvite, FaceProfile
from app.services import faces

THUMB = base64.b64encode(bytes(faces.THUMB_BYTES)).decode()


def face(seed: int, n: int = 6, noise: float = 0.02) -> list[list[float]]:
    """n embeddings of one made-up person: a random direction plus a little noise."""
    rng = random.Random(seed)
    centre = [rng.gauss(0, 1) for _ in range(faces.DIM)]
    out = []
    for _ in range(n):
        v = [c + rng.gauss(0, noise * 10) for c in centre]
        norm = math.sqrt(sum(x * x for x in v))
        out.append([x / norm for x in v])
    return out


def b64(vectors: list[list[float]]) -> str:
    return base64.b64encode(b"".join(struct.pack(f"<{len(v)}f", *v) for v in vectors)).decode()


def body(vectors, **changes):
    return {"model_version": settings.FACE_MODEL_VERSION, "embeddings": b64(vectors), "thumbnail": THUMB,
            "consent": True, **changes}


def add_person(client, name="منى", relation="بنت") -> int:
    r = client.post("/people", json={"name": name, "relation": relation})
    assert r.status_code == 201
    return r.json()["id"]


def invite(client, person_id: int) -> str:
    r = client.post(f"/people/{person_id}/invite")
    assert r.status_code == 201
    url = r.json()["url"]
    assert "/face/enroll.html?t=" in url
    return url.split("?t=")[1]


def enroll(client, name, relation, seed) -> int:
    person_id = add_person(client, name, relation)
    r = client.post(f"/face-api/invites/{invite(client, person_id)}/profile", json=body(face(seed)))
    assert r.status_code == 201, r.text
    return person_id


# ---------------------------------------------------------------- people

def test_person_starts_without_a_face(client):
    person_id = add_person(client)
    [person] = client.get("/people").json()
    assert person == {"id": person_id, "name": "منى", "relation": "بنت", "note": None, "patient_line": None,
                      "face_registered": False, "face_registered_at": None, "invite_pending": False}


def test_person_needs_a_name_and_a_relation(client):
    assert client.post("/people", json={"name": "  ", "relation": "بنت"}).status_code == 422
    assert client.post("/people", json={"name": "منى"}).status_code == 422


def test_invite_for_unknown_person_is_404(client):
    assert client.post("/people/99/invite").status_code == 404


def test_new_people_are_known_to_the_chatbot_context(client, db):
    from app.services.retrieval import retrieve_context

    add_person(client, "سارة", "حفيدة")
    assert "سارة" in str(retrieve_context(db, settings.PATIENT_ID))


# ---------------------------------------------------------------- the link

def test_link_shows_who_it_is_for(client):
    token = invite(client, add_person(client))
    info = client.get(f"/face-api/invites/{token}").json()
    assert info["person_name"] == "منى" and info["relation"] == "بنت"
    assert info["patient_name"] == "Test Patient"
    assert info["model_version"] == settings.FACE_MODEL_VERSION
    assert client.get("/people").json()[0]["invite_pending"] is True


def test_only_the_hash_of_the_token_is_stored(client, db):
    token = invite(client, add_person(client))
    stored = db.query(EnrollInvite).one().token_hash
    assert token not in stored and len(stored) == 64


def test_wrong_token_is_404(client):
    invite(client, add_person(client))
    assert client.get("/face-api/invites/not-the-token").status_code == 404
    assert client.post("/face-api/invites/not-the-token/profile", json=body(face(1))).status_code == 404


def test_a_new_link_cancels_the_old_one(client):
    person_id = add_person(client)
    old, new = invite(client, person_id), invite(client, person_id)
    assert client.get(f"/face-api/invites/{old}").status_code == 404
    assert client.get(f"/face-api/invites/{new}").status_code == 200


def test_expired_link_is_refused(client, db):
    token = invite(client, add_person(client))
    db.query(EnrollInvite).update({"expires_at": clock.now() - timedelta(minutes=1)})
    db.commit()
    assert client.get(f"/face-api/invites/{token}").status_code == 410
    assert client.post(f"/face-api/invites/{token}/profile", json=body(face(1))).status_code == 410


def test_link_works_once(client):
    token = invite(client, add_person(client))
    assert client.post(f"/face-api/invites/{token}/profile", json=body(face(1))).status_code == 201
    assert client.post(f"/face-api/invites/{token}/profile", json=body(face(1))).status_code == 410
    assert client.get(f"/face-api/invites/{token}").status_code == 410


def test_link_uses_the_public_address_when_set(client, monkeypatch):
    monkeypatch.setattr(settings, "PUBLIC_BASE_URL", "https://rekindle.example.com")
    url = client.post(f"/people/{add_person(client)}/invite").json()["url"]
    assert url.startswith("https://rekindle.example.com/face/enroll.html?t=")


# ---------------------------------------------------------------- saving a profile

def test_profile_is_saved_and_reaches_the_device(client):
    person_id = enroll(client, "منى", "بنت", seed=1)
    [person] = client.get("/people").json()
    assert person["face_registered"] is True and person["invite_pending"] is False

    data = client.get("/face-api/profiles").json()
    assert data["model_version"] == settings.FACE_MODEL_VERSION
    [p] = data["profiles"]
    assert (p["id"], p["name"], p["relationship"], p["dim"], p["count"]) == (f"srv-{person_id}", "منى", "بنت", 512, 6)
    got = faces.unpack(base64.b64decode(p["embeddings"]))
    assert all(abs(a - b) < 1e-6 for a, b in zip(got[0], face(1)[0]))
    assert len(base64.b64decode(p["thumbnail"])) == faces.THUMB_BYTES


@pytest.mark.parametrize("changes, status", [
    ({"consent": False}, 422),
    ({"model_version": "arcface-other"}, 409),
    ({"thumbnail": base64.b64encode(b"tiny").decode()}, 422),
    ({"thumbnail": "not base64!"}, 422),
    ({"embeddings": b64(face(1, n=4))}, 422),                         # too few
    ({"embeddings": b64(face(1, n=9))}, 422),                         # too many
    ({"embeddings": base64.b64encode(b"\x00" * 100).decode()}, 422),  # not whole vectors
    ({"embeddings": b64([[0.5] * 512] * 6)}, 422),                    # not unit length
    ({"embeddings": b64([[float("nan")] * 512] * 6)}, 422),
])
def test_bad_profiles_are_refused_and_the_link_stays_usable(client, db, changes, status):
    token = invite(client, add_person(client))
    r = client.post(f"/face-api/invites/{token}/profile", json=body(face(1), **changes))
    assert r.status_code == status
    assert db.query(FaceProfile).count() == 0
    assert client.get(f"/face-api/invites/{token}").status_code == 200


def test_same_face_under_another_name_is_refused_without_naming_anyone(client):
    enroll(client, "منى", "بنت", seed=1)
    token = invite(client, add_person(client, "أحمد", "ابن"))
    r = client.post(f"/face-api/invites/{token}/profile", json=body(face(1, noise=0.03)))
    assert r.status_code == 409
    assert "منى" not in r.text
    assert len(client.get("/face-api/profiles").json()["profiles"]) == 1


def test_two_different_people_are_both_kept(client):
    enroll(client, "منى", "بنت", seed=1)
    enroll(client, "أحمد", "ابن", seed=2)
    assert [p["name"] for p in client.get("/face-api/profiles").json()["profiles"]] == ["منى", "أحمد"]


def test_recording_again_replaces_the_same_persons_profile(client, db):
    person_id = enroll(client, "منى", "بنت", seed=1)
    r = client.post(f"/face-api/invites/{invite(client, person_id)}/profile", json=body(face(1, n=8)))
    assert r.status_code == 201
    assert db.query(FaceProfile).one().count == 8


# ---------------------------------------------------------------- the device's copy

def test_version_changes_only_when_the_list_changes(client):
    empty = client.get("/face-api/profiles").json()["version"]
    person_id = enroll(client, "منى", "بنت", seed=1)
    one = client.get("/face-api/profiles").json()["version"]
    assert one != empty
    assert client.get("/face-api/profiles").json()["version"] == one
    enroll(client, "أحمد", "ابن", seed=2)
    two = client.get("/face-api/profiles").json()["version"]
    assert two != one
    assert client.delete(f"/people/{person_id}/face").status_code == 204
    assert client.get("/face-api/profiles").json()["version"] not in (one, two)


def test_deleting_a_person_removes_face_and_links(client, db):
    person_id = enroll(client, "منى", "بنت", seed=1)
    token = invite(client, person_id)
    assert client.delete(f"/people/{person_id}").status_code == 204
    assert client.get("/people").json() == []
    assert client.get("/face-api/profiles").json()["profiles"] == []
    assert db.query(FaceProfile).count() == 0 and db.query(EnrollInvite).count() == 0
    assert client.get(f"/face-api/invites/{token}").status_code == 404


def test_device_key_guards_the_profiles(client, monkeypatch):
    enroll(client, "منى", "بنت", seed=1)
    monkeypatch.setattr(settings, "FACE_DEVICE_KEY", "glasses-key")
    assert client.get("/face-api/profiles").status_code == 401
    assert client.get("/face-api/profiles", headers={"X-Device-Key": "wrong"}).status_code == 401
    assert client.get("/face-api/profiles", headers={"X-Device-Key": "glasses-key"}).status_code == 200
    assert client.get("/people/device-link").json()["url"].endswith("/face/#key=glasses-key")


def test_profiles_are_never_open_when_sign_in_is_on(client, monkeypatch):
    monkeypatch.setattr(settings, "AUTH_REQUIRED", True)
    monkeypatch.setattr(settings, "AUTH_SECRET", "s" * 40)
    assert client.get("/face-api/profiles").status_code == 503
    assert client.get("/people").status_code == 401          # caregiver only
    assert client.post("/people/1/invite").status_code == 401


# ---------------------------------------------------------------- matching rule

def test_same_person_rule_matches_the_glasses():
    a, same, other = face(1), face(1, noise=0.03), face(2)
    assert faces.is_same_person(same, a, settings.FACE_MATCH_TAU)
    assert not faces.is_same_person(other, a, settings.FACE_MATCH_TAU)
    assert not faces.is_same_person([], a, settings.FACE_MATCH_TAU)


def test_home_and_face_app_are_served(client):
    assert client.get("/").status_code == 200
    r = client.get("/face/enroll.html")
    if r.status_code == 200:                                   # the face app sits beside the backend
        assert "connect-src 'self'" in r.headers["content-security-policy"]
        assert r.headers["cross-origin-embedder-policy"] == "require-corp"
        assert r.headers["cache-control"] == "no-store"
