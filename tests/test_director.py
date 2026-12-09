"""Director loop and style tests with a fake LLM (no API key needed)."""
import json
from pathlib import Path

import pytest

from promo_studio import director, llm, styles
from promo_studio.schema import Brand

ROOT = Path(__file__).resolve().parent.parent


def test_style_registry_and_defaults():
    assert styles.DEFAULT_STYLE == "clear"
    assert set(styles.STYLES.keys()) == {"as_written", "clear", "witty", "story"}
    for sid, prof in styles.STYLES.items():
        assert prof.id == sid
        assert (styles.PROMPTS_DIR / prof.prompt_file).exists()
        assert prof.label and prof.description
    assert styles.get_style("as_written").rewrite is False
    assert styles.get_style("witty").rewrite is True
    with pytest.raises(ValueError):
        styles.get_style("nonexistent")


def test_director_rejects_invented_numbers_then_accepts(monkeypatch):
    brand = Brand.load(ROOT / "brands/jugnu")
    source = (ROOT / "examples/jugnu/content.md").read_text(encoding="utf-8")
    good = json.loads((ROOT / "examples/jugnu/storyboard.json").read_text(encoding="utf-8"))
    bad = json.loads(json.dumps(good))
    bad["scenes"][0]["lines"] = ["Mark papers", "10x faster"]

    calls = {"drafts": 0, "prompts": []}

    def fake_complete(system, user, images=None, max_tokens=8000, config=None):
        calls["prompts"].append(user)
        if "copy brief" in user:
            return '{"hook": ["Still marking"], "tagline": "AI marking", "beats": []}'
        if "SOURCE CONTENT" in user:
            calls["drafts"] += 1
            return "```json\n" + json.dumps(bad if calls["drafts"] == 1 else good) + "\n```"
        if "STORYBOARD:" in user:  # claim check / critic
            return '{"ok": true, "problems": [], "unsupported": []}'
        return json.dumps(good)

    monkeypatch.setattr(llm, "complete", fake_complete)
    sb = director.generate(source, brand, duration=40, log=lambda *a: None)
    assert sb.scenes[0].lines == good["scenes"][0]["lines"]
    assert any('Number "10"' in p for p in calls["prompts"][1:]), "fact check feedback was not sent back"


def test_schema_rejects_missing_cta():
    from pydantic import ValidationError
    from promo_studio.schema import Storyboard

    good = json.loads((ROOT / "examples/jugnu/storyboard.json").read_text(encoding="utf-8"))
    good["scenes"] = good["scenes"][:-1]
    try:
        Storyboard.model_validate(good)
    except ValidationError:
        return
    raise AssertionError("storyboard without a CTA should be invalid")


def test_fit_font_single_line_shrinks_long_hook():
    from promo_studio.composer import CHAR_W, fit_font

    lines = ["Still marking past papers", "by hand?"]
    fs = fit_font(lines, 168, 768, 864, lh=1.18, min_fs=36, single_line=True)
    assert fs < 100
    assert max(len(l) for l in lines) * CHAR_W * fs <= 768 * 0.92 + 1e-6


def test_director_rejects_unsupported_claims_then_accepts(monkeypatch):
    brand = Brand.load(ROOT / "brands/jugnu")
    source = (ROOT / "examples/jugnu/content.md").read_text(encoding="utf-8")
    good = json.loads((ROOT / "examples/jugnu/storyboard.json").read_text(encoding="utf-8"))
    bad = json.loads(json.dumps(good))
    bad["scenes"][2]["tagline"] = "Real-time instant results guaranteed"

    calls = {"drafts": 0, "prompts": []}

    def fake_complete(system, user, images=None, max_tokens=8000, config=None):
        calls["prompts"].append(user)
        if "copy brief" in user:
            return '{"hook": ["Still marking"], "tagline": "AI marking", "beats": []}'
        if "SOURCE CONTENT" in user:
            calls["drafts"] += 1
            return json.dumps(bad if calls["drafts"] == 1 else good)
        if "fact-checker" in system:
            if "Real-time instant results guaranteed" in user:
                return '{"unsupported": ["scene 3: \\"Real-time instant results guaranteed\\" is not in the source notes or approved facts"]}'
            return '{"unsupported": []}'
        return '{"ok": true, "problems": []}'

    monkeypatch.setattr(llm, "complete", fake_complete)
    sb = director.generate(source, brand, duration=40, log=lambda *a: None)
    assert sb.scenes[2].tagline == good["scenes"][2]["tagline"]
    assert calls["drafts"] == 2
    assert any("Unsupported claim:" in p for p in calls["prompts"]), "claim check feedback was not sent back"


def test_as_written_skips_rewrite_and_enforces_verbatim(monkeypatch):
    brand = Brand.load(ROOT / "brands/jugnu")
    source = (
        "Marking every paper by hand takes all weekend. "
        "Teachers build exams from real past papers. "
        "Students see where marks are being lost. "
        "Free pilots are open for schools at jugnu.ai."
    )
    bad = {
        "title": "Jugnu AI",
        "format": "portrait",
        "scenes": [
            {"type": "hook", "lines": ["Marking by hand"], "narration": "Teachers waste weekends grading papers manually."},
            {"type": "brand", "pre": "Meet", "tagline": "Jugnu AI", "narration": "Teachers build exams from real past papers."},
            {"type": "cta", "headline": "Free pilots", "button": "Start", "url": "jugnu.ai",
             "narration": "Free pilots are open for schools at jugnu.ai."},
        ],
    }
    good = {
        "title": "Jugnu AI",
        "format": "portrait",
        "scenes": [
            {"type": "hook", "lines": ["Marking by hand"], "narration": "Marking every paper by hand takes all weekend."},
            {"type": "brand", "pre": "Meet", "tagline": "Jugnu AI", "narration": "Teachers build exams from real past papers."},
            {"type": "screen", "asset": "student_analytics.png", "headline": "See where marks go",
             "narration": "Students see where marks are being lost."},
            {"type": "cta", "headline": "Free pilots", "button": "Start", "url": "jugnu.ai",
             "narration": "Free pilots are open for schools at jugnu.ai."},
        ],
    }

    calls = {"rewrite_called": False, "drafts": 0, "prompts": []}

    def fake_complete(system, user, images=None, max_tokens=8000, config=None):
        calls["prompts"].append(user)
        if "copy brief" in user:
            calls["rewrite_called"] = True
            return "{}"
        if "SOURCE CONTENT" in user:
            calls["drafts"] += 1
            return json.dumps(bad if calls["drafts"] == 1 else good)
        if "fact-checker" in system:
            return '{"unsupported": []}'
        return '{"ok": true, "problems": []}'

    monkeypatch.setattr(llm, "complete", fake_complete)
    sb = director.generate(source, brand, duration=18, style="as_written", log=lambda *a: None)
    assert calls["rewrite_called"] is False
    assert calls["drafts"] == 2
    assert sb.style == "as_written"
    assert any("verbatim" in p.lower() or "words not in source" in p.lower() for p in calls["prompts"])


def test_claim_check_allows_metaphor_rejects_invented_claim(monkeypatch):
    brand = Brand.load(ROOT / "brands/jugnu")
    source = (ROOT / "examples/jugnu/content.md").read_text(encoding="utf-8")
    good = json.loads((ROOT / "examples/jugnu/storyboard.json").read_text(encoding="utf-8"))

    # Metaphorical phrasing in witty mode
    metaphor_sb = json.loads(json.dumps(good))
    metaphor_sb["scenes"][0]["lines"] = ["You're being charged", "by the hour"]
    metaphor_sb["scenes"][0]["narration"] = "Every weekend paper pile charges you by the hour."

    # Invented factual claim in witty mode
    invented_sb = json.loads(json.dumps(good))
    invented_sb["scenes"][2]["tagline"] = "Trusted by 500 schools, guaranteed #1 results"

    claim_system_prompts = []

    def fake_complete(system, user, images=None, max_tokens=8000, config=None):
        if "fact-checker" in system:
            claim_system_prompts.append(system)
            if "Trusted by 500 schools" in user:
                return '{"unsupported": ["scene 3: Trusted by 500 schools, guaranteed #1 results"]}'
            return '{"unsupported": []}'
        if "copy brief" in user:
            return '{"hook": ["Charged by the hour"], "tagline": "No more weekend grading", "beats": []}'
        if "SOURCE CONTENT" in user:
            return json.dumps(metaphor_sb)
        return '{"ok": true, "problems": []}'

    monkeypatch.setattr(llm, "complete", fake_complete)

    from promo_studio.schema import Storyboard

    # Metaphor passes claim check
    assert director.claim_check(Storyboard.model_validate(metaphor_sb), brand, source, style="witty") == []
    # Invented capability/stat/guarantee fails claim check even in witty mode
    rejected = director.claim_check(Storyboard.model_validate(invented_sb), brand, source, style="witty")
    assert len(rejected) == 1 and "500 schools" in rejected[0]
    assert any("Figurative language" in p for p in claim_system_prompts)


def test_visual_presets_applied_per_style(tmp_path, monkeypatch):
    from promo_studio import audio, composer
    from promo_studio.schema import Storyboard

    brand = Brand.load(ROOT / "brands/jugnu")
    sb_data = json.loads((ROOT / "examples/jugnu/storyboard.json").read_text(encoding="utf-8"))
    sb_data["scenes"] = [s for s in sb_data["scenes"] if s["type"] != "manim"]
    sb = Storyboard.model_validate(sb_data)

    mix_calls = []
    monkeypatch.setattr(
        audio,
        "mix",
        lambda total, voice_clips, whoosh_times, out_wav, **kw: mix_calls.append(kw) or out_wav,
    )

    built_witty = composer.build(sb, brand, tmp_path / "witty", no_voice=True, safe_zone="full", style="witty")
    built_story = composer.build(sb, brand, tmp_path / "story", no_voice=True, safe_zone="social", style="story")

    witty_html = (built_witty.project / "index.html").read_text(encoding="utf-8")
    story_html = (built_story.project / "index.html").read_text(encoding="utf-8")

    assert "style-witty" in witty_html
    assert "--cap-scale: 1.08;" in witty_html
    assert "--trans-dur: 0.32s;" in witty_html

    assert "style-story" in story_html
    assert "--cap-scale: 0.96;" in story_html
    assert "--trans-dur: 0.6s;" in story_html

    assert built_witty.total < built_story.total
    assert mix_calls[0]["music_level"] == 0.68
    assert mix_calls[1]["music_level"] == 0.45

