"""Tests for Cutroom Learn 3D toolchain, bundling, KaTeX packaging, and smoke build."""
from pathlib import Path

from promo_studio import composer, learn


def test_learn_bundle_and_offline_katex(tmp_path):
    built = composer.build_learn_test("tower_com", tmp_path / "learn_test", duration=9.0, fps=30, log=lambda *a: None)
    proj = built.project
    html = (proj / "index.html").read_text(encoding="utf-8")

    assert (proj / "vendor" / "learn_tower_com.js").exists()
    assert (proj / "katex" / "katex.min.css").exists()
    assert list((proj / "katex" / "fonts").glob("*.woff2")), "KaTeX local woff2 fonts missing"
    assert "cdn" not in html.lower() and "https://" not in html.lower()
    assert 'data-fps="30"' in html and 'data-duration="9.000"' in html

    # Second build reuses cached bundle cleanly without rebuilding.
    built2 = composer.build_learn_test("tower_com", tmp_path / "learn_test_2", duration=9.0, fps=30, log=lambda *a: None)
    assert (built2.project / "vendor" / "learn_tower_com.js").read_bytes() == (proj / "vendor" / "learn_tower_com.js").read_bytes()
    assert len(learn.bundle_hash("tower_com")) == 12
