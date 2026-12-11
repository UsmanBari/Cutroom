"""Tests for Cutroom Learn lesson planner, Node precompute truth checks, number provenance, and API."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.server import create_app
from promo_studio import lesson_director, llm
from promo_studio.schema import Brand, Storyboard

ROOT = Path(__file__).resolve().parent.parent


def _tower_storyboard(d_max: float = 0.30, extra_num: str = "") -> dict:
    return {
        "title": "Will this tower fall?",
        "format": "portrait",
        "style": "clear",
        "intensity": "cinematic",
        "fps": 30,
        "captions": True,
        "chapter_hud": True,
        "rail": ["QUESTION", "STACK", "EDGE", "FALL"],
        "scenes": [
            {
                "type": "hook",
                "chapter": "question",
                "lines": ["Will this", "tower fall?"],
                "emphasis": ["fall?"],
                "narration": "Can six overhanging blocks stay standing if every step leans farther out?",
            },
            {
                "type": "split",
                "chapter": "experiment",
                "narration": f"Slide 6 blocks by 0.30 until x-bar crosses 0.5 and it falls. {extra_num}".strip(),
                "min_duration": 8.0,
                "card": {
                    "type": "eqcard",
                    "title": "// centre of mass",
                    "latex": r"\bar{x} = \frac{\sum_i m_i x_i}{\sum_i m_i}",
                    "sliders": [{"label_latex": "d", "signal": "d", "min": 0.0, "max": 0.30, "fmt": ".2f"}],
                    "readouts": [{"label_latex": r"\bar{x}", "signal": "com_x", "fmt": ".2f", "warn_when": "com_x > base_edge"}],
                    "status": [
                        {"when": "fallen > 0.5", "text": "past the base -> falls", "tone": "bad"},
                        {"when": "com_x <= base_edge", "text": "inside the base", "tone": "ok"},
                    ],
                },
                "sim": {
                    "type": "sim3d",
                    "template": "tower_com",
                    "params": {"n_blocks": 6, "d_max": d_max},
                    "camera": "pull_back_on_event:release",
                    "sync": {"release": "falls"},
                },
            },
            {
                "type": "kinetic",
                "chapter": "reveal",
                "text": "Past 0.5 tips.",
                "effect": "reveal",
                "sub": "base edge threshold",
                "narration": "Once average position x-bar passes half the base width, gravity topples the stack.",
            },
            {
                "type": "statement",
                "chapter": "takeaway",
                "text": "Balance needs [support] underneath",
                "sub": "Keep the centre of mass inside the base edge.",
                "narration": "A tower stands only while its centre of mass stays above its base.",
            },
        ],
    }


def _lr_storyboard(eta: float) -> dict:
    return {
        "title": "Why big learning rates break training",
        "format": "portrait",
        "style": "clear",
        "intensity": "cinematic",
        "fps": 30,
        "captions": True,
        "chapter_hud": True,
        "rail": ["QUESTION", "OVERSHOOT", "STABLE"],
        "scenes": [
            {
                "type": "hook",
                "chapter": "question",
                "lines": ["Why did the", "ball fly off?"],
                "emphasis": ["fly off?"],
                "narration": "Why can turning up the learning rate make gradient descent climb instead of falling?",
            },
            {
                "type": "split",
                "chapter": "overshoot",
                "narration": f"With learning rate {eta}, each step overshoots across the steep valley.",
                "min_duration": 8.0,
                "card": {
                    "type": "eqcard",
                    "title": "// gradient descent",
                    "latex": r"x_{t+1} = x_t - \eta \nabla f(x_t)",
                    "sliders": [{"label_latex": r"\eta", "signal": "eta", "min": 0.02, "max": 1.2, "fmt": ".2f"}],
                    "readouts": [{"label_latex": r"\text{loss}", "signal": "loss", "fmt": ".2f", "warn_when": "overshot > 0.5"}],
                    "status": [
                        {"when": "overshot > 0.5", "text": "overshoots higher", "tone": "bad"},
                        {"when": "overshot <= 0.5", "text": "stepping down", "tone": "ok"},
                    ],
                },
                "sim": {
                    "type": "sim3d",
                    "template": "loss_surface_ball",
                    "params": {"expr": "0.35*x**2 + 1.15*y**2", "x0": 2.2, "y0": 1.1, "eta": eta, "steps": 7},
                    "camera": "pull_back_on_event:overshoot",
                    "sync": {"overshoot": "overshoots"},
                },
            },
            {
                "type": "kinetic",
                "chapter": "reveal",
                "text": "Too big bounces.",
                "effect": "reveal",
                "sub": "curvature sets the limit",
                "narration": "When the step multiplier flips past the opposite wall, each jump lands higher than before.",
            },
            {
                "type": "statement",
                "chapter": "takeaway",
                "text": "Keep [learning rate] smaller",
                "sub": "Smaller steps stay safely inside the valley.",
                "narration": "Smaller learning rates prevent overshoot and let training settle smoothly at the bottom.",
            },
        ],
    }


def test_lesson_verify_catches_false_overshoot_and_untraced_number():
    brand = Brand(name="Cutroom Learn", theme="dark")

    # eta=0.25 never overshoots, yet storyboard claims "overshoots" -> Node precompute must catch it!
    sb_bad_lr = Storyboard.model_validate(_lr_storyboard(eta=0.25))
    probs_lr, log_lr = lesson_director.verify_lesson_storyboard(
        sb_bad_lr, "Why big learning rates break training", "", brand, 26.0
    )
    assert any("overshoot" in p.lower() for p in probs_lr)
    assert log_lr["precompute_traces"][0]["events_fired"] == ["start", "converged"]

    # Good eta=0.98 genuinely triggers overshoot
    sb_good_lr = Storyboard.model_validate(_lr_storyboard(eta=0.98))
    probs_good, log_good = lesson_director.verify_lesson_storyboard(
        sb_good_lr, "Why big learning rates break training", "", brand, 26.0
    )
    assert probs_good == []
    assert "overshoot" in log_good["precompute_traces"][0]["events_fired"]

    # Untraced invented percentage in narration ("over 87.5 percent")
    sb_bad_num = Storyboard.model_validate(_tower_storyboard(d_max=0.30, extra_num="It succeeds 87.5 percent."))
    probs_num, log_num = lesson_director.verify_lesson_storyboard(
        sb_bad_num, "Why does a tower fall?", "", brand, 26.0
    )
    assert any("87.5" in p for p in probs_num)
    assert any(row["canon"] == "87.5" and row["status"] == "untraced" for row in log_num["number_trace"])


def test_generate_lesson_critic_and_api(monkeypatch, tmp_path):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("PROMO_LLM", "gemini")

    calls: list[str] = []

    def fake_complete(system, user, images=None, max_tokens=4000, config=None):
        calls.append(system[:30])
        if "teaching criteria" in system:
            # Fail critic on round 1 with missing_definition, pass on round 2
            if sum("teaching criteria" in c or "rigorous STEM" in c for c in calls) == 1:
                return json.dumps({
                    "ok": False,
                    "problems": ["Define learning rate in plain words in scene 2."],
                    "verdict": {"misconception_risk": "ok", "missing_definition": "define eta", "unanswered_hook": "ok", "unclear_takeaway": "ok"},
                })
            return json.dumps({"ok": True, "problems": [], "verdict": {"misconception_risk": "ok", "missing_definition": "ok", "unanswered_hook": "ok", "unclear_takeaway": "ok"}})
        return json.dumps(_lr_storyboard(eta=0.98))

    monkeypatch.setattr(llm, "complete", fake_complete)
    brand = Brand.load(ROOT / "brands/kaelybr")
    sb, check_log = lesson_director.generate_lesson(
        "Why big learning rates break training",
        level="beginner",
        brand=brand,
        duration=26.0,
        log=lambda *a: None,
    )
    assert sb.scenes[0].type == "hook"
    assert check_log["rounds_used"] == 2
    assert check_log["ok"] is True
    assert all(row["status"] == "traced" for row in check_log["number_trace"])

    app = create_app(data_dir=tmp_path / "data", sync_jobs=True)
    client = TestClient(app)
    resp = client.post("/api/plan-lesson", json={"brand_id": "kaelybr", "topic": "Why big learning rates break training", "duration": 26})
    assert resp.status_code == 200
    body = resp.json()
    assert body["job"]["state"] == "done"
    assert body["job"]["mode"] == "lesson"
    assert body["job"]["check_log"]["ok"] is True

    vresp = client.post("/api/lesson/verify", json={"brand_id": "kaelybr", "topic": "Tower", "duration": 26, "storyboard": _tower_storyboard()})
    assert vresp.status_code == 200
    assert vresp.json()["ok"] is True


def test_katex_dash_prefix_and_statement_bracket_dedup():
    from promo_studio import composer
    from promo_studio.learn import registry as learn_registry
    from promo_studio.schema import StatementScene

    # Dash-prefixed LaTeX must pass without Node treating '-\\eta' as a CLI flag
    learn_registry.validate_katex(r"-\eta \nabla f(x_t)")

    # Statement layout must not produce double brackets when highlight already has brackets
    st = StatementScene(text="Scale without [rotation]", highlight="rotation", narration="Summary.")
    out = composer._statement_layout(st, 900.0, 1200.0, 1.0)
    assert out["st_pre"] == "Scale without "
    assert out["st_mid"] == "rotation"
    assert out["st_post"] == ""
