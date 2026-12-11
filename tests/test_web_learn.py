"""Tests for Prompt 07: web app Lesson mode, template gallery API, and accuracy blocking."""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.server import create_app
from promo_studio import composer

ROOT = Path(__file__).resolve().parent.parent


def _valid_lesson_sb() -> dict:
    return {
        "title": "When does a leaning tower fall?",
        "format": "portrait",
        "style": "clear",
        "intensity": "cinematic",
        "fps": 30,
        "captions": True,
        "chapter_hud": True,
        "rail": ["LEAN", "SAFE", "TAKEAWAY"],
        "scenes": [
            {
                "type": "split",
                "chapter": "experiment",
                "hook_text": "When does a leaning tower fall?",
                "narration": "Slide 6 blocks outward by 0.30 until average position x-bar passes 0.5 and it falls.",
                "min_duration": 8.0,
                "card": {
                    "type": "eqcard",
                    "title": "// centre of mass",
                    "latex": r"\bar{x} = \frac{\sum_i m_i x_i}{\sum_i m_i}",
                    "sliders": [{"label_latex": "d", "signal": "d", "min": 0.0, "max": 0.30, "fmt": ".2f"}],
                    "readouts": [{"label_latex": r"\bar{x}", "signal": "com_x", "fmt": ".2f", "warn_when": "com_x > base_edge"}],
                    "status": [{"when": "fallen > 0.5", "text": "falls", "tone": "bad"}],
                },
                "sim": {
                    "type": "sim3d",
                    "template": "tower_com",
                    "params": {"n_blocks": 6, "d_max": 0.30},
                    "sync": {"release": "falls"},
                },
            },
            {
                "type": "sim3d",
                "template": "tower_com",
                "chapter": "safe overhang",
                "overlay_latex": r"\bar{x} \le 0.5",
                "params": {"n_blocks": 6, "d_max": 0.14},
                "narration": "Keep each step at 0.14 so x-bar stays inside 0.5 and the tower stands steady.",
                "min_duration": 7.4,
            },
            {
                "type": "statement",
                "chapter": "takeaway",
                "text": "Balance holds while [$\\bar{x}$] sits above the base",
                "highlight": "$\\bar{x}$",
                "sub": "Keep average overhang inside 0.5.",
                "narration": "A tower stands only while x-bar sits above the base.",
                "min_duration": 3.0,
            },
        ],
    }


def test_learn_templates_gallery_and_routes(tmp_path):
    app = create_app(data_dir=tmp_path / "data", sync_jobs=True)
    client = TestClient(app)

    r_page = client.get("/templates")
    assert r_page.status_code == 200
    assert 'id="view-templates"' in r_page.text
    assert 'data-mode="lesson"' in r_page.text

    r_api = client.get("/api/learn/templates")
    assert r_api.status_code == 200
    items = r_api.json()
    ids = {it["id"] for it in items}
    assert {"tower_com", "loss_surface_ball", "bridge_load", "classifier_boundary", "embedding_space"}.issubset(ids)
    assert {"linear_transform", "eigenvectors", "pca_projection"}.issubset(ids)


def test_lesson_render_blocks_red_check_and_marks_library_share(monkeypatch, tmp_path):
    # Patch heavy media calls so endpoint validation, queue metadata, library, and share HTML are tested fast.
    def fake_build(sb, brand, out_dir, log=print, **kw):
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "timeline.json").write_text("{}", encoding="utf-8")
        return composer.Built(out_dir, 14.0, [{"i": 0, "t0": 0.0, "dur": 14.0, "type": "hook"}], 30)

    def fake_render(built, out_mp4, **kw):
        out_mp4.write_bytes(b"\x00\x00\x00\x18ftypmp42")
        return out_mp4

    def fake_sheet(mp4, timeline, out_png, W, H):
        out_png.write_bytes(b"\x89PNG\r\n\x1a\n")
        return out_png

    monkeypatch.setattr(composer, "build", fake_build)
    monkeypatch.setattr(composer, "render", fake_render)
    monkeypatch.setattr(composer, "contact_sheet", fake_sheet)
    monkeypatch.setattr("app.jobs._make_thumb", lambda src, dst: dst.write_bytes(b"\xff\xd8\xff\xe0"))

    app = create_app(data_dir=tmp_path / "data", sync_jobs=True)
    client = TestClient(app)

    # Red failed check: d_max = 0.05 never falls, yet scene claims "it falls" -> must block render with 422!
    bad = _valid_lesson_sb()
    bad["scenes"][0]["sim"]["params"]["d_max"] = 0.05
    r_bad = client.post(
        "/api/render",
        json={
            "brand_id": "kaelybr",
            "storyboard": bad,
            "mode": "lesson",
            "topic": "Why does a tower fall?",
            "level": "beginner",
        },
    )
    assert r_bad.status_code == 422
    assert "Accuracy checks failed" in r_bad.text

    # Valid lesson renders and stores mode="lesson" + topic in library & /v/<id> share page
    good = _valid_lesson_sb()
    r_ok = client.post(
        "/api/render",
        json={
            "brand_id": "kaelybr",
            "storyboard": good,
            "mode": "lesson",
            "topic": "Why does a tower fall?",
            "level": "beginner",
            "safe_zone": "full",
        },
    )
    assert r_ok.status_code == 200
    vid_id = r_ok.json()["job"]["video_id"]

    vids = client.get("/api/videos").json()
    assert len(vids) == 1
    assert vids[0]["mode"] == "lesson"
    assert vids[0]["topic"] == "Why does a tower fall?"

    share = client.get(f"/v/{vid_id}")
    assert share.status_code == 200
    assert "Lesson" in share.text
    assert "Why does a tower fall?" in share.text
