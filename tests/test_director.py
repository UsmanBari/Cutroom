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


def test_intensity_profiles_and_fps_resolution():
    from promo_studio import composer, schema

    assert styles.DEFAULT_INTENSITY == "standard"
    assert set(styles.INTENSITIES.keys()) == {"calm", "standard", "cinematic"}
    assert styles.get_intensity("calm").atmosphere == "off"
    assert styles.get_intensity("calm").kinetic_effects == ("reveal", "strike")
    assert styles.get_intensity("cinematic").fps == 60
    assert styles.combine("witty", "standard") == styles.get_style("witty")

    calm_witty = styles.combine("witty", "calm")
    assert calm_witty.duration_mult > styles.get_style("witty").duration_mult
    assert calm_witty.music_level < styles.get_style("witty").music_level

    sb_cin = schema.Storyboard(
        title="Test",
        intensity="cinematic",
        scenes=[
            schema.KineticScene(text="CONTEXT", effect="split"),
            schema.ChaosScene(labels=["a", "b", "c"], resolve="grid"),
            schema.StatementScene(text="Prove it?"),
        ],
    )
    assert composer.resolve_fps(sb_cin) == 60
    assert composer.resolve_fps(sb_cin, fps=30) == 30


def test_new_scenes_schema_and_illustrative_rule(tmp_path):
    from pydantic import ValidationError
    from promo_studio import composer, schema

    brand = Brand.load(ROOT / "brands/jugnu")
    source = "Teachers check exams in 3 rounds with 500 words max."

    # Invents 98% inside UI mockup WITHOUT illustrative=True -> rejected
    sb_unmarked = schema.Storyboard(
        title="Mock",
        format="landscape",
        intensity="cinematic",
        chapter_hud=True,
        rail=["CLAIM", "PROOF"],
        scenes=[
            schema.KineticScene(text="CLAIM", effect="outline", chapter="the claim"),
            schema.UIScene(
                title="Extraction",
                illustrative=False,
                chapter="the proof",
                components=[
                    schema.UIFields(
                        title="Check",
                        rows=[schema.UIFieldRow(label="Carrier", value="Acme", badge="98%", tone="ok")],
                    )
                ],
                narration="Teachers check exams with clear criteria.",
            ),
            schema.ChaosScene(labels=["doc one", "doc two", "doc three"], resolve="grid", narration="Inputs settle in order.", chapter="the proof"),
            schema.StatementScene(text="Can you prove it?", highlight="prove it", narration="Can you prove it?", chapter="close"),
        ],
    )
    probs = director.check(sb_unmarked, brand, source, duration=10, intensity="cinematic")
    assert any("98" in p and "sample_values" in p for p in probs)

    # illustrative=True WITHOUT listing "98%" in sample_values still fails
    sb_unmarked.scenes[1].illustrative = True
    probs_missing_sv = director.check(sb_unmarked, brand, source, duration=10, intensity="cinematic")
    assert any("98" in p and "sample_values" in p for p in probs_missing_sv)

    # Listing "98%" in sample_values allows it, while an unlisted invented number (e.g. 42) still fails
    sb_unmarked.scenes[1].sample_values = ["98%"]
    assert director.check(sb_unmarked, brand, source, duration=10, intensity="cinematic") == []

    sb_unmarked.scenes[1].components[0].rows.append(schema.UIFieldRow(label="Other", value="42%", badge="", tone="warn"))
    probs_unlisted = director.check(sb_unmarked, brand, source, duration=10, intensity="cinematic")
    assert any("42" in p for p in probs_unlisted)
    sb_unmarked.scenes[1].components[0].rows.pop()

    # Calm intensity forbids outline kinetic + chapter_hud
    sb_unmarked.chapter_hud = True
    calm_probs = director.check(sb_unmarked, brand, source, duration=10, intensity="calm")
    assert any("outline" in p for p in calm_probs)
    assert any("chapter_hud" in p for p in calm_probs)

    # Composer renders HUD on/off, sample data tag, ui-stage scale, and omits captions on ui/chaos
    built_cin = composer.build(sb_unmarked, brand, tmp_path / "cin", no_voice=True, safe_zone="full", intensity="cinematic")
    html_cin = (built_cin.project / "index.html").read_text(encoding="utf-8")
    assert "hud-ch" in html_cin and "sample data" in html_cin and 'data-fps="60"' in html_cin
    assert "min(100vw, 100vh) / 1080 * 1.75" in html_cin
    assert "Teachers check exams" not in html_cin.split('<div class="caps clip"', 1)[1].split("</div>\n", 1)[0]

    sb_unmarked.chapter_hud = False
    sb_unmarked.scenes[0].effect = "reveal"
    built_calm = composer.build(sb_unmarked, brand, tmp_path / "calm", no_voice=True, safe_zone="social", intensity="calm")
    html_calm = (built_calm.project / "index.html").read_text(encoding="utf-8")
    assert 'class="hud-ch"' not in html_calm and 'data-fps="30"' in html_calm

    # Schema rejects >4 UI components or statement without text
    with pytest.raises(ValidationError):
        schema.UIScene(components=[
            schema.UIChips(tags=["a", "b"]),
            schema.UIChips(tags=["c", "d"]),
            schema.UIChips(tags=["e", "f"]),
            schema.UIChips(tags=["g", "h"]),
            schema.UIChips(tags=["i", "j"]),
        ])


def test_claim_check_rejects_overreaching_rewrite(monkeypatch):
    from promo_studio.schema import Storyboard

    brand = Brand.load(ROOT / "brands/jugnu")
    source = "The platform measures performance, not credentials, through practical tasks."
    base = json.loads((ROOT / "examples/jugnu/storyboard.json").read_text(encoding="utf-8"))
    overreaching = json.loads(json.dumps(base))
    overreaching["scenes"][1]["items"] = ["Credentials alone prove nothing", "Manual grading"]
    overreaching["scenes"][1]["narration"] = "Credentials alone prove nothing."

    seen_prompts = []

    def fake_complete(system, user, images=None, max_tokens=8000, config=None):
        if "fact-checker" in system:
            seen_prompts.append(system)
            if "credentials alone prove nothing" in user.lower():
                return '{"unsupported": ["scene 2: \\"Credentials alone prove nothing\\" overreaches source \\"measures performance, not credentials\\""]}'
            return '{"unsupported": []}'
        return '{"ok": true, "problems": []}'

    monkeypatch.setattr(llm, "complete", fake_complete)
    probs = director.claim_check(Storyboard.model_validate(overreaching), brand, source, style="witty")
    assert len(probs) == 1 and "credentials alone prove nothing" in probs[0].lower()
    assert any("credentials alone prove nothing" in p.lower() and "overreaching rewrites" in p.lower() for p in seen_prompts)


