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
