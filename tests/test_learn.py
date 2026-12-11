"""Tests for Cutroom Learn toolchain, schemas, safe expressions, KaTeX, and layout bands."""
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from promo_studio import composer, director, learn
from promo_studio.learn import registry
from promo_studio.schema import Brand, EqCardScene, Sim3dScene, SplitScene, Storyboard

ROOT = Path(__file__).resolve().parent.parent


def test_learn_bundle_and_offline_katex(tmp_path):
    built = composer.build_learn_test("tower_com", tmp_path / "learn_test", duration=9.0, fps=30, log=lambda *a: None)
    proj = built.project
    html = (proj / "index.html").read_text(encoding="utf-8")

    assert (proj / "vendor" / "learn_tower_com.js").exists()
    assert (proj / "katex" / "katex.min.css").exists()
    assert list((proj / "katex" / "fonts").glob("*.woff2")), "KaTeX local woff2 fonts missing"
    assert "cdn" not in html.lower() and "https://" not in html.lower()
    assert 'data-fps="30"' in html and 'data-duration="9.000"' in html

    built2 = composer.build_learn_test("tower_com", tmp_path / "learn_test_2", duration=9.0, fps=30, log=lambda *a: None)
    assert (built2.project / "vendor" / "learn_tower_com.js").read_bytes() == (proj / "vendor" / "learn_tower_com.js").read_bytes()
    assert len(learn.bundle_hash("tower_com")) == 12


def test_learn_registry_params_katex_and_safe_expr():
    manifest = registry.get_template("tower_com")
    assert "com_x" in manifest["signals"]
    cleaned = registry.validate_params("tower_com", {"n_blocks": 5})
    assert cleaned["n_blocks"] == 5 and cleaned["d_max"] == 0.30

    with pytest.raises(ValueError, match="exceeds maximum"):
        registry.validate_params("tower_com", {"d_max": 2.5})

    with pytest.raises(ValueError, match="Unknown param"):
        registry.validate_params("tower_com", {"bogus": 1})

    registry.validate_katex(r"\bar{x} = \frac{\sum_i m_i x_i}{\sum_i m_i}")
    with pytest.raises(ValueError, match="KaTeX error"):
        registry.validate_katex(r"\frac{1}{")

    env = {"com_x": 0.65, "base_edge": 0.50, "fallen": 0}
    assert registry.safe_eval_expr("com_x > base_edge", env) is True
    assert registry.safe_eval_expr("com_x <= base_edge and fallen == 0", env) is False

    for bad in ("__import__('os')", "open('x')", "com_x.__class__", "1 if True else 2"):
        with pytest.raises(registry.SafeExprError):
            registry.safe_eval_expr(bad, env)


def test_learn_scenes_schema_and_director_checks():
    brand = Brand.load(ROOT / "brands/jugnu")
    demo = json.loads((ROOT / "examples/learn/tower_com_demo.json").read_text(encoding="utf-8"))
    sb = Storyboard.model_validate(demo)
    source = "Centre of mass moves outward past 0.5 (0.50) until it falls, whereas 0.14 stops at 0.35."
    assert director.check(sb, brand, source, duration=20, intensity="cinematic") == []

    # Reject unknown signal in eqcard slider
    bad_sig = json.loads(json.dumps(demo))
    bad_sig["scenes"][0]["card"]["sliders"][0]["signal"] = "not_a_signal"
    probs = director.check(Storyboard.model_validate(bad_sig), brand, source, duration=15, intensity="cinematic")
    assert any("not_a_signal" in p for p in probs)

    # Reject bad LaTeX in eqcard
    bad_tex = json.loads(json.dumps(demo))
    bad_tex["scenes"][0]["card"]["latex"] = r"\left( x"
    probs_tex = director.check(Storyboard.model_validate(bad_tex), brand, source, duration=15, intensity="cinematic")
    assert any("KaTeX" in p for p in probs_tex)

    # Reject unsafe status expression
    bad_expr = json.loads(json.dumps(demo))
    bad_expr["scenes"][0]["card"]["status"][0]["when"] = "__import__('os')"
    probs_expr = director.check(Storyboard.model_validate(bad_expr), brand, source, duration=15, intensity="cinematic")
    assert any("Disallowed" in p for p in probs_expr)

    # Split rejects missing card/sim
    with pytest.raises(ValidationError):
        SplitScene.model_validate({"type": "split", "sim": {"type": "sim3d", "template": "tower_com"}})


def test_split_layout_bands_and_live_signals(tmp_path):
    chrome = composer.find_headless_chrome()
    if not chrome:
        pytest.skip("Headless Chrome not installed")

    brand = Brand.load(ROOT / "brands/kaelybr")
    sb = Storyboard.load(ROOT / "examples/learn/tower_com_demo.json")
    for sz in ("full", "social"):
        built = composer.build(sb, brand, tmp_path / sz, no_voice=True, safe_zone=sz, log=lambda *a: None)
        audit = composer.check_learn_bands(built, samples=5)
        assert audit["ok"], f"Band violation in safe_zone={sz}: {audit['violations']}"


def test_kokoro_native_timings_pronounce_and_event_sync(tmp_path):
    from promo_studio import voice

    if not (voice.MODEL_DIR / "kokoro-v1.0.onnx").exists():
        pytest.skip("Kokoro model not downloaded")

    # Verify all 10 Learn pronunciation overrides map cleanly to phoneme vocab
    expected_terms = {"eigenvector", "softmax", "sigma", "mu", "x-bar", "ReLU", "Adam", "PCA", "logits", "gradient"}
    assert expected_terms.issubset(voice.LEARN_PRONOUNCE.keys())
    for term, ipa in voice.LEARN_PRONOUNCE.items():
        ph = voice._phonemes(f"Test {term} now.", voice.LEARN_PRONOUNCE)
        assert ipa in ph, f"IPA override for {term} was not applied: {ph}"

    # Verify Jugnu marketing pronunciation remains unchanged
    ph_jugnu = voice._phonemes("Meet Jugnu today.", {"Jugnu": "dʒˈʊɡnuː"})
    assert "dʒˈʊɡnuː" in ph_jugnu

    # Synthesize a real line and verify native timestamps + cache
    cache = tmp_path / "cache"
    line = voice.synth("Slide each block outward until x-bar passes and the stack falls.", "bm_daniel", 1.05, cache, voice.LEARN_PRONOUNCE)
    assert line.timing_source == "kokoro"
    assert len(line.words) == 11
    assert all(0.0 <= a < b <= line.duration + 0.01 for _, a, b in line.words)
    assert (cache / f"{line.wav.stem}.words.json").exists()

    # Cached read hits JSON cleanly
    line2 = voice.synth("Slide each block outward until x-bar passes and the stack falls.", "bm_daniel", 1.05, cache, voice.LEARN_PRONOUNCE)
    assert line2.words == line.words

    # Verify composer event sync aligns release_at to "falls" word start (+- 1 frame at 30fps = 0.033s)
    brand = Brand.load(ROOT / "brands/kaelybr")
    sb = Storyboard.load(ROOT / "examples/learn/tower_com_demo.json")
    built = composer.build(sb, brand, tmp_path / "sync_run", safe_zone="full", log=lambda *a: None)
    sync_info = built.timeline[0]["sync"]["release"]
    assert abs(sync_info["event_t"] - sync_info["word_t"]) <= (1 / 30.0)
    html = (built.project / "index.html").read_text(encoding="utf-8")
    assert "cap-learn" in html and 'data-latex="\\bar{x}"' in html
