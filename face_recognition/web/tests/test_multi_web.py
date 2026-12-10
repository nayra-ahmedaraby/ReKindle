"""Several people at once (multi.html), end to end in headless Google Chrome with a fake camera:
enrolled A (left), a stranger (middle) and enrolled B (right) in the same frames.

    python web/tools/make_multi_fixture.py          (once; LFW public images)
    python -m pytest -q web/tests/test_multi_web.py

Checks: A and B are both named, at the same time; the stranger is never named; no other name
appears; nothing leaves the page's own origin.
"""
import json
import os
import time

import pytest

from test_web import FAKE_CAM, FX, mjpeg, origin, pw, wait  # noqa: F401  (pytest fixtures)

MULTI = os.path.join(FX, "multi")
pytestmark = pytest.mark.skipif(not os.path.isdir(MULTI), reason="run web/tools/make_multi_fixture.py first")

ADD_GALLERY_JS = """async (gallery) => {
  const G = await import('/js/gallery.js');
  await G.deleteAll();
  for (const p of gallery)
    await G.saveProfile({ id: p.id, name: p.name, relationship: p.relationship, modelVersion: p.modelVersion,
                          embeddings: p.embeddings.map((e) => Float32Array.from(e)), thumbnail: null });
  return (await G.loadProfiles("any")).length;
}"""


def test_several_people_named_together(pw, origin, tmp_path):  # noqa: F811
    fx = json.load(open(os.path.join(FX, "multi.json")))
    gallery = [dict(g, modelVersion=fx["model"]) for g in fx["gallery"]]
    cam = mjpeg(str(tmp_path / "multi.mjpeg"), [os.path.join(MULTI, f) for f in sorted(os.listdir(MULTI))])
    requests = []
    ctx = pw.chromium.launch_persistent_context(
        str(tmp_path / "profile"), channel="chrome", headless=True,
        args=FAKE_CAM + [f"--use-file-for-fake-video-capture={cam}"])
    try:
        ctx.on("request", lambda r: requests.append(r.url))
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(f"{origin}/multi.html")
        wait(page, "window.__rekindle && window.__rekindle.ready")
        assert page.evaluate(ADD_GALLERY_JS, gallery) == 2
        page.goto(f"{origin}/multi.html?autostart")
        s = wait(page, "window.__rekindle.ready && window.__rekindle.frames >= 60 && window.__rekindle", timeout=240)
        banner = page.inner_text("#bannerText")
    finally:
        ctx.close()

    print("\nstats:", json.dumps(s), "\nbanner:", banner)
    ids = {g["name"]: g["id"] for g in gallery}
    assert s["faces"].get("3", 0) >= 0.8 * s["frames"], s["faces"]        # all three faces found in most frames
    assert set(s["named"]) == {ids["A"], ids["B"]}, s["named"]           # both enrolled people, nobody else
    assert s["maxNamedTogether"] == 2                                    # ... at the same time
    assert "A, your test" in banner and "B, your test" in banner
    assert banner.index("A, your test") > banner.index("B, your test")   # front camera is mirrored: B is on the viewer's left
    assert "1 person I'm not sure about" in banner                      # the stranger
    foreign = [u for u in requests if not (u.startswith(origin) or u.startswith("data:") or u.startswith("blob:"))]
    assert foreign == [], foreign
