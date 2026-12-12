"""Tests for Prompt 09 quality pass: visual-first runtime rules, KaTeX symbol auto-rendering,
noise removal, Manim >=55% frame width coverage, and 0.5s blank-frame detector.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image

from promo_studio import composer, lesson_director
from promo_studio.learn.manim import runner as manim_runner
from promo_studio.schema import Brand, Storyboard

ROOT = Path(__file__).resolve().parent.parent


def test_text_only_scene_count_and_25pct_runtime_checks():
    brand = Brand.load(ROOT / "brands/prism")

    # 1. Two text-only scenes (hook + kinetic + statement) must fail immediately
    sb_too_many = Storyboard.model_validate({
        "title": "Slide-heavy bad short",
        "scenes": [
            {"type": "hook", "lines": ["When does it fall?"], "narration": "When does a tower fall?"},
            {
                "type": "sim3d",
                "template": "tower_com",
                "params": {"n_blocks": 6, "d_max": 0.30},
                "narration": "Slide 6 blocks by 0.30 until x-bar passes 0.5 and it falls.",
            },
            {"type": "kinetic", "text": "Gravity wins.", "narration": "Gravity pulls the stack down."},
            {"type": "statement", "text": "Stay inside 0.5.", "narration": "Keep x-bar over the base."},
        ],
    })
    probs1, _ = lesson_director.verify_lesson_storyboard(sb_too_many, "Tower", "", brand, 20.0, run_precompute=False)
    assert any("Too many text-only scenes" in p for p in probs1)

    # 2. Only 1 text-only scene (closing statement), but > 25% of total runtime -> must fail
    sb_over_25 = Storyboard.model_validate({
        "title": "Long statement",
        "scenes": [
            {
                "type": "sim3d",
                "template": "tower_com",
                "params": {"n_blocks": 6, "d_max": 0.30},
                "narration": "Slide 6 blocks by 0.30 until it falls.",
                "min_duration": 6.0,
            },
            {
                "type": "sim3d",
                "template": "tower_com",
                "params": {"n_blocks": 6, "d_max": 0.14},
                "narration": "At 0.14 the stack stays steady.",
                "min_duration": 6.0,
            },
            {
                "type": "statement",
                "text": "Stay inside the base",
                "narration": "A leaning tower remains standing only as long as the combined centre of mass stays directly above the base.",
                "min_duration": 6.5,
            },
        ],
    })
    probs2, log2 = lesson_director.verify_lesson_storyboard(sb_over_25, "Tower", "", brand, 18.0, run_precompute=False)
    assert log2["text_only_runtime_pct"] > 25.0
    assert any("25.0% maximum" in p for p in probs2)


def test_katex_symbol_rendering_and_decoration_noise_removed(tmp_path):
    brand = Brand.load(ROOT / "brands/prism")
    sb = Storyboard.model_validate({
        "title": "Symbol test",
        "scenes": [
            {
                "type": "sim3d",
                "template": "tower_com",
                "hook_text": "When does x-bar cross 0.5?",
                "params": {"n_blocks": 6, "d_max": 0.30},
                "narration": "As blocks slide, x-bar crosses 0.5 and falls.",
            },
            {
                "type": "sim3d",
                "template": "tower_com",
                "overlay_latex": r"\bar{x} \le 0.5",
                "params": {"n_blocks": 6, "d_max": 0.14},
                "narration": "Smaller steps keep x-bar inside the base.",
            },
            {
                "type": "statement",
                "text": "[x-bar] sits above the base",
                "highlight": "x-bar",
                "sub": "Keep lambda and eta bounded.",
                "narration": "Keep x-bar above the base.",
            },
        ],
    })
    built = composer.build(sb, brand, tmp_path / "sym", no_voice=True)
    html = (built.project / "index.html").read_text(encoding="utf-8")

    # x-bar, lambda, eta in statements, hook overlays, and captions are wrapped in .cap-katex
    assert 'class="cap-katex" data-latex="\\bar{x}"' in html
    assert 'class="cap-katex" data-latex="\\lambda"' in html
    assert 'class="cap-katex" data-latex="\\eta"' in html

    # Decoration noise removed by default; HUD/progress kept; browser bar hidden in Learn mode
    assert 'class="blob b1"' not in html
    assert 'class="stage-frame' not in html
    assert 'class="particles' not in html
    assert ".has-learn .browser .bar { display: none; }" in html


def test_manim_55pct_width_and_blank_frame_check(tmp_path):
    # Render eigenvectors with derivation on warped grid in both Light and Dark palettes (draft quality for test speed)
    for bg in ("#FFFDF7", "#0B1220"):
        clip, _ = manim_runner.render_math2d(
            "eigenvectors",
            {"matrix": [[2, 1], [1, 2]], "show_grid": True, "show_derivation": True},
            6.5,
            1080,
            1920,
            tmp_path / "cache",
            fps=30,
            quality="draft",
            bg_color=bg,
            log=lambda *a: None,
        )
        cov = composer.check_math2d_coverage(clip, 6.5, min_width_ratio=0.55)
        assert cov["ok"], f"Manim coverage failed for bg={bg}: {cov}"
        blank_chk = composer.check_video_frames(clip, 6.5, step_sec=1.0)
        assert blank_chk["ok"], f"Unexpected blank frame in Manim clip bg={bg}: {blank_chk}"


def test_prompt10_caption_math_merge_and_no_brackets(tmp_path):
    brand = Brand.load(ROOT / "brands/gradml")
    sb = Storyboard.model_validate({
        "title": "Determinant and eta",
        "scenes": [
            {
                "type": "sim3d",
                "template": "loss_surface_ball",
                "params": {"eta": 0.4},
                "narration": "Check det(A) = 3. With eta too big, steps overshoot.",
            },
            {
                "type": "sim3d",
                "template": "loss_surface_ball",
                "params": {"eta": 0.12},
                "camera": "orbit_slow",
                "narration": "With smaller eta, gradient descent settles cleanly into the minimum.",
            },
            {
                "type": "statement",
                "text": "Shrink [eta] and stay stable",
                "highlight": "eta",
                "narration": "Keep eta small.",
            },
        ],
    })
    built = composer.build(sb, brand, tmp_path / "p10", no_voice=True)
    html = (built.project / "index.html").read_text(encoding="utf-8")

    # Token-soup "det ( A ) = 3 ." merges into one KaTeX span without trailing dot
    assert 'data-latex="\\det(A) = 3"' in html
    assert ">.<" not in html
    assert ".cap-katex .katex * { color: inherit !important;" in html
    # Lesson mode disables statement brackets in both HTML/CSS and layout
    assert ".has-learn .st-hl.has-br::before" in html
    assert 'class="st-hl has-br"' not in html


def test_prompt10_duration_target_and_no_repeated_collapse():
    brand = Brand.load(ROOT / "brands/gradml")
    sb_repeat = Storyboard.model_validate({
        "title": "Repeat fail",
        "scenes": [
            {
                "type": "sim3d",
                "template": "tower_com",
                "params": {"n_blocks": 6, "d_max": 0.30},
                "narration": "With shift 0.30 and 6 blocks, the stack crosses 0.5 and collapses immediately.",
            },
            {
                "type": "sim3d",
                "template": "tower_com",
                "params": {"n_blocks": 7, "d_max": 0.32},
                "narration": "With shift 0.32 and 7 blocks, it falls again in the exact same way.",
            },
            {
                "type": "statement",
                "text": "Keep x-bar inside",
                "highlight": "x-bar",
                "narration": "Keep x-bar inside the base.",
            },
        ],
    })
    probs_rep, _ = lesson_director.verify_lesson_storyboard(
        sb_repeat, "Tower fall", "", brand, 40.0, run_precompute=True, check_duration=True
    )
    assert any("exact same outcome" in p for p in probs_rep)
    assert any("Estimated video length" in p for p in probs_rep)


def test_prompt10_defaults_gradml_look():
    from fastapi.testclient import TestClient
    from app.server import PlanLessonRequest, VerifyLessonRequest, app

    assert PlanLessonRequest(topic="Eigenvectors").brand_id == "gradml"
    assert VerifyLessonRequest(storyboard={"title": "t", "scenes": []}).brand_id == "gradml"
    client = TestClient(app)
    r_js = client.get("/static/js/app.js")
    assert r_js.status_code == 200
    assert 'state.brands.some((b) => b.id === "gradml")' in r_js.text


def test_prompt11_one_loss_surface_and_offtopic_guard():
    brand = Brand.load(ROOT / "brands/gradml")

    # Mixing two different loss functions in one lesson must fail deterministically
    sb_mixed_loss = Storyboard.model_validate({
        "title": "Mixed surfaces",
        "scenes": [
            {
                "type": "sim3d",
                "template": "loss_surface_ball",
                "params": {"expr": "0.35*x**2 + 1.15*y**2", "eta": 0.98},
                "narration": "Eta 0.98 overshoots.",
            },
            {
                "type": "math2d",
                "template": "gradient_descent_2d",
                "params": {"expr": "0.20*x**2 + 1.80*y**2", "lr": 0.28},
                "narration": "Contours step inward.",
            },
            {
                "type": "statement",
                "text": "Keep $\\eta$ below 0.87",
                "narration": "Keep eta small.",
            },
        ],
    })
    probs_mix, _ = lesson_director.verify_lesson_storyboard(
        sb_mixed_loss, "Why can a big learning rate break training?", "", brand, 40.0, run_precompute=False
    )
    assert any("multiple different loss surface functions" in p for p in probs_mix)

    # Off-topic SVD / circle_to_ellipse inside an eigenvectors lesson must fail
    sb_svd = Storyboard.model_validate({
        "title": "Eigenvectors",
        "scenes": [
            {
                "type": "math2d",
                "template": "linear_transform",
                "params": {"matrix": [[2, 1], [1, 2]]},
                "narration": "Matrix A transforms space.",
            },
            {
                "type": "math2d",
                "template": "circle_to_ellipse",
                "params": {"matrix": [[2.0, 0.8], [0.2, 1.3]]},
                "narration": "Singular values stretch the circle.",
            },
            {
                "type": "statement",
                "text": "Eigenvectors stay on their span",
                "narration": "Eigenvectors never rotate.",
            },
        ],
    })
    probs_svd, _ = lesson_director.verify_lesson_storyboard(
        sb_svd, "What is an eigenvector?", "", brand, 40.0, run_precompute=False
    )
    assert any("off-topic for an eigenvectors lesson" in p for p in probs_svd)


def test_prompt11_loss_precompute_growth_and_oscillates():
    brand = Brand.load(ROOT / "brands/gradml")

    # Real divergence at eta=0.98 (> 2/2.30 = 0.87) grows step-by-step; eta=0.65 oscillates downward and cannot be labeled 'diverges'
    sb_bad_status = Storyboard.model_validate({
        "title": "Learning rate",
        "scenes": [
            {
                "type": "sim3d",
                "template": "loss_surface_ball",
                "params": {"expr": "0.35*x**2 + 1.15*y**2", "x0": 2.5, "y0": 1.8, "eta": 0.98, "steps": 7},
                "narration": "At eta 0.98 the ball overshoots and diverges cleanly.",
            },
            {
                "type": "sim3d",
                "template": "loss_surface_ball",
                "params": {"expr": "0.35*x**2 + 1.15*y**2", "x0": 2.5, "y0": 1.8, "eta": 0.65, "steps": 7},
                "camera": "orbit_slow",
                "narration": "At eta 0.65 the ball diverges higher up the slope.",
            },
            {
                "type": "statement",
                "text": "Stay below curvature bound",
                "narration": "Keep eta small.",
            },
        ],
    })
    probs, log = lesson_director.verify_lesson_storyboard(
        sb_bad_status, "Learning rate", "", brand, 40.0, run_precompute=True
    )
    tables = {row["eta"]: row for row in log["loss_tables"]}
    assert tables[0.98]["regime"] == "diverges"
    assert tables[0.98]["losses"][-1] > tables[0.98]["losses"][0]
    assert tables[0.65]["regime"] == "oscillates"
    assert any("does not fire" in p or "never fires" in p or "do not grow" in p for p in probs)


def test_prompt11_caption_spacing_and_katex_fonts():
    css_tmpl = (ROOT / "promo_studio/templates/base.html.j2").read_text(encoding="utf-8")
    assert ".cap > span" in css_tmpl
    assert "\n.cap span {" not in css_tmpl
    render_mjs = (ROOT / "promo_studio/learn/manim/_render_katex.mjs").read_text(encoding="utf-8")
    assert "data:font/woff2;base64" in render_mjs
    eig_py = (ROOT / "promo_studio/learn/manim/eigenvectors.py").read_text(encoding="utf-8")
    assert 'PALETTE["vec_a"]' in eig_py and 'PALETTE["vec_b"]' in eig_py
    assert "col_gap = 0.46" in eig_py
    from promo_studio.learn.manim import _base, environment
    assert _base._katex_asset_key(r"\det(A)", "#F4F7FA", True) == environment.katex_asset_key(r"\det(A)", "#F4F7FA", True)


def test_prompt12_manifests_hook_event_and_gold_big_lr():
    import json
    from promo_studio.learn import registry as learn_registry

    for p in sorted((ROOT / "promo_studio/learn/templates").glob("*.json")):
        data = json.loads(p.read_text(encoding="utf-8"))
        assert data.get("hook_event"), f"Missing hook_event in {p.name}"
        assert learn_registry.get_hook_event("sim3d", data["id"]) == data["hook_event"]
    for p in sorted((ROOT / "promo_studio/learn/manim").glob("*.json")):
        data = json.loads(p.read_text(encoding="utf-8"))
        assert data.get("hook_event"), f"Missing hook_event in {p.name}"
        assert learn_registry.get_hook_event("math2d", data["id"]) == data["hook_event"]

    gold = Storyboard.load(ROOT / "examples/learn/gold_big_lr.json")
    brand = Brand.load(ROOT / "brands/gradml")
    probs, log = lesson_director.verify_lesson_storyboard(
        gold,
        "Why can a big learning rate break training?",
        "Use 0.35*x**2 + 1.15*y**2 with curvature L=2.30 and stability bound 2/L=0.87.",
        brand,
        40.0,
        run_precompute=True,
        check_duration=True,
        check_retention=True,
    )
    assert probs == [], f"Gold storyboard failed checks: {probs}"
    assert log["hook_word_count"] <= 12
    assert 55.0 <= log["reveal_est_pct"] <= 82.0
    assert log["max_visual_gap_est_s"] <= 3.5


def test_prompt12_retention_checks_and_procedural_sfx_loudnorm(tmp_path):
    from promo_studio import audio
    import numpy as np
    import soundfile as sf

    brand = Brand.load(ROOT / "brands/gradml")
    sb_bad = Storyboard.load(ROOT / "examples/learn/gold_big_lr.json")
    sb_bad.scenes[0].narration = "You would honestly expect a much bigger learning step to train faster, consequently failing."
    sb_bad.scenes[0].is_reveal = True
    sb_bad.scenes[3].is_reveal = False
    probs, _ = lesson_director.verify_lesson_storyboard(
        sb_bad, "Why can a big learning rate break training?", "", brand, 40.0, run_precompute=False, check_retention=True
    )
    assert any("<= 12 words" in p for p in probs)
    assert any("textbook phrasing" in p for p in probs)
    assert any("60%-80%" in p for p in probs)

    # Procedural SFX generators & calibrated 2-pass -14 LUFS / -1 dBTP mix
    vo = tmp_path / "vo.wav"
    t = np.linspace(0, 3.0, int(audio.SR * 3.0), endpoint=False)
    sig = (0.16 * np.sin(2 * np.pi * 190 * t) + 0.04 * np.sin(2 * np.pi * 420 * t)).astype(np.float32)
    sf.write(vo, sig, audio.SR)
    out_wav = tmp_path / "mix.wav"
    audio.mix(
        4.0,
        [(0.1, vo)],
        [1.5],
        out_wav,
        music="auto",
        sfx_events=[
            {"t": 0.0, "kind": "hook"},
            {"t": 0.5, "kind": "tick", "pitch": 1.15},
            {"t": 1.1, "kind": "warning"},
            {"t": 1.8, "kind": "thud", "impact": 0.9},
            {"t": 2.4, "kind": "chime"},
        ],
        sfx_level="subtle",
    )
    assert out_wav.exists()
    meas = audio.measure_loudness(out_wav)
    assert -15.0 <= meas["lufs"] <= -13.0, meas
    assert meas["true_peak_dbtp"] <= -0.8, meas


def test_prompt12_voice_default_and_punchy_captions_builder(tmp_path):
    from promo_studio import voice

    brand = Brand.load(ROOT / "brands/gradml")
    assert brand.voice == "af_heart"
    assert not brand.voice.startswith("blend_")
    assert voice.DEFAULT_LEARN_VOICE == "af_heart"

    gold = Storyboard.load(ROOT / "examples/learn/gold_big_lr.json")
    built = composer.build(gold, brand, tmp_path / "ret", no_voice=True)
    html = (built.project / "index.html").read_text(encoding="utf-8")
    assert "cap cap-learn is-punchy" in html
    assert 'class="cap-key"' in html
    assert "window.__hookReprise" in html
    assert '"hook_offset": 1.1' in html
    assert built.metrics is not None
    assert built.metrics["first_spoken_word_s"] <= 0.30
    assert built.metrics["max_visual_gap_s"] <= 3.5


def test_prompt13_tower_substack_truth_badges_hook_and_loss_symbol(tmp_path):
    import json
    from promo_studio import lesson_director

    brand = Brand.load(ROOT / "brands/gradml")

    # 1. N=7, d=0.15: com_x=0.45 <= 0.50, yet worst_overhang=0.525 > 0.50 at level 1 -> falls!
    pre = lesson_director.run_node_precompute("tower_com", {"n_blocks": 7, "d_max": 0.15, "release_at": 3.5}, duration=7.0, fps=30)
    assert abs(pre["signals"]["com_x"]["max"] - 0.45) < 1e-3
    assert abs(pre["signals"]["worst_overhang"]["max"] - 0.525) < 1e-3
    assert pre["signals"]["worst_level"]["end"] == 1
    assert pre["signals"]["fallen"]["max"] == 1
    assert len(pre.get("checkpoints") or []) == 5

    # 2. Physics-contradiction guard: precompute falls while storyboard says "stays completely safe/stable" -> fail
    bad_sb = Storyboard.model_validate({
        "title": "Contradiction",
        "captions": "learn",
        "scenes": [
            {
                "type": "split",
                "hook_text": "Does this tower stay safe?",
                "narration": "With seven blocks and 0.15 overhang, this tower stays completely safe inside the base.",
                "card": {
                    "type": "eqcard",
                    "latex": r"\max_k \bar{x}_k \le 0.50",
                    "sliders": [{"label_latex": "d", "signal": "d", "min": 0.0, "max": 0.5, "fmt": ".2f"}],
                    "readouts": [
                        {"label_latex": r"\text{worst}", "signal": "worst_overhang", "fmt": ".2f", "warn_when": "worst_overhang > base_edge"},
                        {"label_latex": r"\bar{x}", "signal": "com_x", "fmt": ".2f"},
                    ],
                    "status": [
                        {"when": "fallen > 0.5", "text": "falling", "tone": "bad"},
                        {"when": "worst_overhang > base_edge", "text": "past the edge, about to tip", "tone": "warn"},
                        {"when": "worst_overhang <= base_edge", "text": "stable", "tone": "ok"},
                    ],
                },
                "sim": {"type": "sim3d", "template": "tower_com", "params": {"n_blocks": 7, "d_max": 0.15, "release_at": 3.5}},
            },
            {
                "type": "split",
                "narration": "Test loss clash.",
                "card": {
                    "type": "eqcard",
                    "latex": r"x_{t+1} = x_t - \eta \nabla f(x_t)",
                    "readouts": [{"label_latex": "L", "signal": "loss", "fmt": ".2f"}],
                    "status": [{"when": "overshot <= 0.5", "text": "converges", "tone": "ok"}],
                },
                "sim": {"type": "sim3d", "template": "loss_surface_ball", "params": {"eta": 0.25}},
            },
            {
                "type": "statement",
                "text": "Keep [$\\bar{x} \\le 0.50$] always",
                "highlight": "$\\bar{x} \\le 0.50$",
                "narration": "Keep x-bar under 0.50 always.",
            },
        ],
    })
    probs, _ = lesson_director.verify_lesson_storyboard(
        bad_sb, "Tower fall", "", brand, 40.0, run_precompute=True, check_retention=True
    )
    assert any("stays stable/standing" in p and "FALLS" in p for p in probs), probs
    assert any("Symbol clash" in p and "signal='loss'" in p for p in probs), probs
    assert any("EVERY sub-stack" in p for p in probs), probs

    # 3. Hook Frame 0 starts mid-lean (d in 0.25..0.30, past the edge) via composer hook_offset
    hook_sb = Storyboard.model_validate({
        "title": "Why does a tower fall?",
        "captions": "learn",
        "scenes": [
            {
                "type": "split",
                "hook_text": "Why isn't this falling yet?",
                "narration": "Six blocks lean far over the edge before gravity triggers a collapse.",
                "emphasis": ["collapse"],
                "card": {
                    "type": "eqcard",
                    "latex": r"\max_k \bar{x}_k \le 0.50",
                    "sliders": [{"label_latex": "d", "signal": "d", "min": 0.0, "max": 0.5, "fmt": ".2f"}],
                    "readouts": [{"label_latex": r"\text{worst}", "signal": "worst_overhang", "fmt": ".2f"}],
                    "status": [
                        {"when": "fallen > 0.5", "text": "falling", "tone": "bad"},
                        {"when": "worst_overhang > base_edge", "text": "past the edge, about to tip", "tone": "warn"},
                        {"when": "worst_overhang <= base_edge", "text": "stable", "tone": "ok"},
                    ],
                },
                "sim": {
                    "type": "sim3d", "template": "tower_com",
                    "params": {"n_blocks": 6, "d_max": 0.30, "slide_start": 0.2, "slide_end": 2.0, "release_at": 4.0},
                    "sync": {"release": "collapse"},
                },
            },
            {
                "type": "sim3d", "template": "tower_com", "params": {"n_blocks": 6, "d_max": 0.14},
                "camera": "orbit_slow", "narration": "A smaller 0.14 step stays safe.",
            },
            {"type": "statement", "text": "Every sub-stack must stay $\\le 0.50$", "narration": "Every sub-stack overhang stays inside half a block."},
        ],
    })
    built_tw = composer.build(hook_sb, brand, tmp_path / "tw_hook", no_voice=True)
    tl_tw = json.loads((tmp_path / "tw_hook" / "timeline.json").read_text(encoding="utf-8"))
    html_tw = (built_tw.project / "index.html").read_text(encoding="utf-8")
    # slide_start=0.2, slide_end=2.0 -> hook_offset = 1.604 -> u=0.78 -> d ~ 0.271 (inside 0.25..0.30)
    assert '"hook_offset": 1.604' in html_tw
    assert '"slide_end": 2.0' in html_tw
    assert tl_tw["scenes"][0]["sync"]["release"]["event_t"] > 1.0


