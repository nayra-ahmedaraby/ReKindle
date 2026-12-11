"""When something is not set up, the server says what, instead of failing silently."""
from app.config import settings
from app.models import PushSubscription
from app.routers import people
from app.services import push_sender


def test_device_link_says_when_face_files_are_missing(client, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "FACE_WEB_DIR", str(tmp_path))
    (tmp_path / "index.html").write_text("x")
    assert client.get("/people/device-link").json()["face_ready"] is False

    for name in ("models/w600k_mbf.onnx", "models/blaze_face_short_range.tflite",
                 "vendor/ort/ort.wasm.min.mjs", "vendor/mediapipe/vision_bundle.mjs"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("x")
    assert people.face_app_ready() is True
    assert client.get("/people/device-link").json()["face_ready"] is True


def _vapid(monkeypatch, key):
    monkeypatch.setattr(settings, "VAPID_PUBLIC_KEY", "public-key")
    monkeypatch.setattr(settings, "VAPID_PRIVATE_KEY", key)
    monkeypatch.setattr(settings, "VAPID_SUBJECT", "mailto:team@example.com")


def test_push_problem_names_the_missing_key_file(tmp_path, monkeypatch):
    _vapid(monkeypatch, str(tmp_path / "private_key.pem"))
    assert "private_key.pem" in push_sender.push_problem()
    (tmp_path / "private_key.pem").write_text("key")
    assert push_sender.push_problem() is None
    monkeypatch.setattr(settings, "VAPID_PUBLIC_KEY", "")
    assert "VAPID_PUBLIC_KEY" in push_sender.push_problem()


def test_test_push_says_no_device_is_subscribed(client, monkeypatch):
    _vapid(monkeypatch, "private_key.pem")
    body = client.post("/reminders/test").json()
    assert body == {"sent": False, "subscriptions": 0, "problem": "no_subscription"}


def test_test_push_says_the_key_file_is_missing(client, db, tmp_path, monkeypatch):
    _vapid(monkeypatch, str(tmp_path / "private_key.pem"))
    db.add(PushSubscription(patient_id=settings.PATIENT_ID, endpoint="https://fcm.googleapis.com/x",
                            p256dh="k", auth="a"))
    db.commit()
    body = client.post("/reminders/test").json()
    assert body["sent"] is False and body["subscriptions"] == 1
    assert body["problem"] == "key_file_missing"
