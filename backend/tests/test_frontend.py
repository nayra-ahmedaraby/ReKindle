"""One server for everything: the built web app is served next to the API."""
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.main import mount_frontend

HTML = {"accept": "text/html,application/xhtml+xml"}


def make_app(dist):
    app = FastAPI()

    @app.get("/patient")
    def patient_api():
        return {"id": 1, "name": "Hassan"}

    @app.get("/")
    def fallback():
        return {"page": "fallback"}

    return app, mount_frontend(app, dist)


def build(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("console.log(1)")
    (tmp_path / "index.html").write_text("<!doctype html><title>Rekindle app</title>")
    (tmp_path / "sw.js").write_text("// sw")
    return tmp_path


def test_not_built_changes_nothing(tmp_path):
    app, mounted = make_app(tmp_path)
    assert mounted is False
    assert TestClient(app).get("/", headers=HTML).json() == {"page": "fallback"}


def test_browser_gets_the_app_on_its_pages(tmp_path):
    app, mounted = make_app(build(tmp_path))
    assert mounted is True
    client = TestClient(app)
    for path in ("/", "/patient", "/caregiver", "/login"):
        r = client.get(path, headers=HTML)
        assert r.status_code == 200 and "Rekindle app" in r.text, path


def test_the_apps_own_request_still_gets_the_api(tmp_path):
    app, _ = make_app(build(tmp_path))
    client = TestClient(app)
    assert client.get("/patient", headers={"accept": "application/json"}).json() == {"id": 1, "name": "Hassan"}
    assert client.get("/patient").json() == {"id": 1, "name": "Hassan"}


def test_app_files_are_served(tmp_path):
    app, _ = make_app(build(tmp_path))
    client = TestClient(app)
    assert client.get("/assets/app.js").status_code == 200
    assert client.get("/sw.js").status_code == 200
    assert client.get("/manifest.webmanifest").status_code == 404  # not in this build


def test_home_says_where_the_app_is_or_how_to_build_it(client, monkeypatch):
    from app import main

    monkeypatch.setattr(main, "_WEB_APP_BUILT", False)
    assert "npm run build" in client.get("/").json()["detail"]
    monkeypatch.setattr(main, "_WEB_APP_BUILT", True)
    assert client.get("/").json()["web_app"] == "/patient"
