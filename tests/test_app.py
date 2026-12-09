"""FastAPI web app API tests using TestClient and fake LLM/renderer."""
from __future__ import annotations

import io
import json
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from app.server import create_app
from promo_studio import composer, llm

ROOT = Path(__file__).resolve().parent.parent


def _png_bytes(rgba: tuple[int, int, int, int]) -> bytes:
    im = Image.new("RGBA", (32, 32), rgba)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def test_health_brands_voices_and_example(tmp_path):
    app = create_app(data_dir=tmp_path, sync_jobs=True)
    client = TestClient(app)

    h = client.get("/api/health")
    assert h.status_code == 200
    assert h.json()["ok"] is True

    brands = client.get("/api/brands")
    assert brands.status_code == 200
    data = brands.json()
    assert any(b["id"] == "jugnu" and len(b["screens"]) >= 5 for b in data)

    voices = client.get("/api/voices")
    assert voices.status_code == 200
    assert any(v["id"] == "af_heart" for v in voices.json())

    st_resp = client.get("/api/styles")
    assert st_resp.status_code == 200
    style_ids = {s["id"] for s in st_resp.json()}
    assert style_ids == {"as_written", "clear", "witty", "story"}

    ex = client.get("/api/example/jugnu")
    assert ex.status_code == 200
    assert ex.json()["brand_id"] == "jugnu"
    assert len(ex.json()["storyboard"]["scenes"]) >= 3


def test_plan_endpoint_with_fake_llm(tmp_path, monkeypatch):
    app = create_app(data_dir=tmp_path, sync_jobs=True)
    client = TestClient(app)

    source = (ROOT / "examples/jugnu/content.md").read_text(encoding="utf-8")
    good = json.loads((ROOT / "examples/jugnu/storyboard.json").read_text(encoding="utf-8"))

    def fake_complete(system, user, images=None, max_tokens=8000, config=None):
        if "copy brief" in user:
            return '{"hook": ["Still marking"], "tagline": "AI marking", "beats": []}'
        if "STORYBOARD:" in user:
            return '{"ok": true, "problems": [], "unsupported": []}'
        return json.dumps(good)

    monkeypatch.setattr(llm, "complete", fake_complete)

    resp = client.post(
        "/api/plan",
        json={"brand_id": "jugnu", "content": source, "duration": 40, "format": "portrait", "style": "witty"},
    )
    assert resp.status_code == 200
    job_id = resp.json()["job_id"]

    job = client.get(f"/api/jobs/{job_id}").json()
    assert job["state"] == "done"
    assert job["style"] == "witty"
    assert job["storyboard"]["style"] == "witty"
    assert job["storyboard"]["title"] == good["title"]


def test_render_validation_422_and_share_page(tmp_path, monkeypatch):
    app = create_app(data_dir=tmp_path, sync_jobs=True)
    client = TestClient(app)

    good = json.loads((ROOT / "examples/jugnu/storyboard.json").read_text(encoding="utf-8"))
    bad = json.loads(json.dumps(good))
    bad["scenes"] = bad["scenes"][:-1]  # missing CTA

    bad_resp = client.post("/api/render", json={"brand_id": "jugnu", "storyboard": bad})
    assert bad_resp.status_code == 422
    assert "detail" in bad_resp.json()

    seen_safe_zones = []
    seen_styles = []

    def fake_build(sb, brand, out_dir, log=print, no_voice=False, safe_zone="social", style=None):
        seen_safe_zones.append(safe_zone)
        seen_styles.append(style)
        log("[voice] fake")
        log("[manim] fake")
        log("[compose] fake")
        proj = out_dir / "project"
        proj.mkdir(parents=True, exist_ok=True)
        (out_dir / "timeline.json").write_text('{"total": 10, "scenes": []}', encoding="utf-8")
        return composer.Built(proj, 42.6, [{"i": 0, "type": "hook", "t0": 0.0, "dur": 3.0, "narration": ""}])

    def fake_render(built, out_mp4, quality="looks", log=print, progress=None):
        if progress:
            progress(0.5)
            progress(1.0)
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        out_mp4.write_bytes(b"fake-mp4-bytes")
        return out_mp4

    def fake_sheet(mp4, timeline, out_png, W, H):
        out_png.write_bytes(_png_bytes((20, 30, 40, 255)))
        return out_png

    monkeypatch.setattr(composer, "build", fake_build)
    monkeypatch.setattr(composer, "render", fake_render)
    monkeypatch.setattr(composer, "contact_sheet", fake_sheet)
    monkeypatch.setattr("app.jobs._make_thumb", lambda mp4, thumb: thumb.write_bytes(b"fake-jpg"))

    ok_resp = client.post(
        "/api/render",
        json={"brand_id": "jugnu", "storyboard": good, "safe_zone": "full", "style": "witty"},
    )
    assert ok_resp.status_code == 200
    job_id = ok_resp.json()["job_id"]

    job = client.get(f"/api/jobs/{job_id}").json()
    assert job["state"] == "done"
    assert seen_safe_zones == ["full"]
    assert seen_styles == ["witty"]
    vid = job["video_id"]
    assert vid

    videos = client.get("/api/videos").json()
    assert len(videos) == 1
    assert videos[0]["id"] == vid
    assert videos[0]["safe_zone"] == "full"
    assert videos[0]["style"] == "witty"

    share = client.get(f"/v/{vid}")
    assert share.status_code == 200
    html = share.text
    assert "Style: Witty" in html
    assert 'property="og:title"' in html
    assert 'property="og:image"' in html
    assert 'property="og:video"' in html
    assert 'property="og:type" content="video.other"' in html
    assert 'name="twitter:card" content="player"' in html


def test_brand_creation_and_passcode_guard(tmp_path, monkeypatch):
    app = create_app(data_dir=tmp_path, sync_jobs=True)
    client = TestClient(app)

    brand_payload = {
        "name": "Acme One",
        "url": "acme.one",
        "colors": {"bg": "#F7F9FA", "ink": "#16202C", "primary": "#2F6FED", "accent": "#8BD450"},
        "voice": "am_michael",
        "facts": ["Acme One cuts report time in half."],
    }
    resp = client.post(
        "/api/brands",
        data={
            "brand": json.dumps(brand_payload),
            "screen_meta": json.dumps([
                {"filename": "dash.png", "description": "Main dashboard", "focus": {"x": 0.1, "y": 0.2, "w": 0.5, "h": 0.4}}
            ]),
        },
        files=[
            ("logo", ("logo.png", _png_bytes((255, 255, 255, 0)), "image/png")),
            ("screens", ("dash.png", _png_bytes((200, 210, 220, 255)), "image/png")),
        ],
    )
    assert resp.status_code == 200
    saved = resp.json()
    assert saved["id"] == "acme-one"
    assert saved["logo_transparent"] is True
    assert saved["screens"][0]["focus"]["x"] == 0.1

    monkeypatch.setenv("APP_PASSCODE", "secret123")
    unauth = client.post("/api/render", json={"brand_id": "jugnu", "storyboard": {}})
    assert unauth.status_code == 401
