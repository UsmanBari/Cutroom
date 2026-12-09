"""Director loop test with a fake LLM (no API key needed).

Round 1 the fake model invents a number ("10x faster") -> the fact check must catch it.
Round 2 it returns a clean storyboard -> must be accepted.
"""
import json
from pathlib import Path

from promo_studio import director, llm
from promo_studio.schema import Brand

ROOT = Path(__file__).resolve().parent.parent


def test_director_rejects_invented_numbers_then_accepts(monkeypatch):
    brand = Brand.load(ROOT / "brands/jugnu")
    source = (ROOT / "examples/jugnu/content.md").read_text()
    good = json.loads((ROOT / "examples/jugnu/storyboard.json").read_text())
    bad = json.loads(json.dumps(good))
    bad["scenes"][0]["lines"] = ["Mark papers", "10x faster"]

    calls = {"n": 0, "prompts": []}

    def fake_complete(system, user, images=None, max_tokens=8000):
        calls["n"] += 1
        calls["prompts"].append(user)
        if "SOURCE CONTENT" in user and calls["n"] == 1:
            return "```json\n" + json.dumps(bad) + "\n```"
        if "STORYBOARD:" in user:  # critic
            return '{"ok": true, "problems": []}'
        return json.dumps(good)

    monkeypatch.setattr(llm, "complete", fake_complete)
    sb = director.generate(source, brand, duration=40, log=lambda *a: None)
    assert sb.scenes[0].lines == good["scenes"][0]["lines"]
    assert any('Number "10"' in p for p in calls["prompts"][1:]), "fact check feedback was not sent back"


def test_schema_rejects_missing_cta():
    from pydantic import ValidationError
    from promo_studio.schema import Storyboard

    good = json.loads((ROOT / "examples/jugnu/storyboard.json").read_text())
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

    def fake_complete(system, user, images=None, max_tokens=8000):
        calls["prompts"].append(user)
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
