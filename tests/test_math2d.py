"""Tests for math2d Manim templates, safe math parser, sympy step checks, and caching."""
from __future__ import annotations

import numpy as np
import pytest

from promo_studio import director
from promo_studio.learn import manim as learn_manim
from promo_studio.learn import registry as learn_registry
from promo_studio.learn.manim import pca_projection
from promo_studio.schema import Brand, Storyboard


def test_manim_manifests_and_validation():
    templates = learn_registry.list_manim_templates()
    expected = {
        "linear_transform",
        "eigenvectors",
        "circle_to_ellipse",
        "pca_projection",
        "gradient_descent_2d",
        "equation_morph",
    }
    assert expected.issubset(templates.keys())

    cleaned = learn_registry.validate_manim_params("linear_transform", {"matrix": [[2, 1], [1, 2]]})
    assert cleaned["matrix"] == [[2.0, 1.0], [1.0, 2.0]]
    assert cleaned["show_determinant"] is True
    assert cleaned["grid_range"] == 4

    with pytest.raises(KeyError):
        learn_registry.get_manim_template("nonexistent_tpl")

    with pytest.raises(ValueError, match="Unknown param"):
        learn_registry.validate_manim_params("linear_transform", {"bogus": 1})

    with pytest.raises(ValueError, match="2x2"):
        learn_registry.validate_manim_params("linear_transform", {"matrix": [[1, 2, 3], [4, 5, 6]]})

    with pytest.raises(ValueError, match="exceeds maximum"):
        learn_registry.validate_manim_params("gradient_descent_2d", {"steps": 99})


def test_eigenvectors_refuses_complex_and_matches_numpy():
    summary = learn_manim.compute_template_summary("eigenvectors", {"matrix": [[2, 1], [1, 2]]})
    assert summary["eigenvalues"] == [3.0, 1.0]

    # 90-degree rotation has eigenvalues +i and -i -> must refuse clearly
    with pytest.raises(ValueError, match="complex eigenvalues"):
        learn_registry.validate_manim_params("eigenvectors", {"matrix": [[0, -1], [1, 0]]})


def test_safe_math_parser():
    val = learn_registry.eval_math_func("0.5*x**2 + cos(y) - 1", x=2.0, y=0.0)
    assert abs(val - 2.0) < 1e-9

    gx, gy = learn_registry.eval_math_grad("0.35*x**2 + 1.15*y**2", x=2.0, y=1.0)
    assert abs(gx - 1.4) < 1e-5
    assert abs(gy - 2.3) < 1e-5

    for bad in [
        "__import__('os').system('echo hi')",
        "x.__class__",
        "eval('x')",
        "z + 1",
        "x**99",
        "sin(x, y)",
        "lambda x: x",
    ]:
        with pytest.raises(learn_registry.SafeExprError):
            learn_registry.validate_math_func(bad, allowed_vars=("x", "y"))

    with pytest.raises(ValueError):
        learn_registry.validate_manim_params("gradient_descent_2d", {"expr": "__import__('sys').exit(1)"})


def test_sympy_step_checks():
    good = learn_registry.check_equation_steps_sympy([
        "(x + 1)^2 = x^2 + 2*x + 1",
        "2*x + 4 = 10",
        "x = 3",
    ])
    assert good[0]["checked"] is True and good[0]["ok"] is True
    assert good[2]["checked"] is True and good[2]["ok"] is True

    # Symbolic matrix derivation cannot be simplified cleanly -> marked unchecked rather than crash
    sym_steps = learn_registry.check_equation_steps_sympy([
        r"A v = \lambda v",
        r"\det(A - \lambda I) = 0",
    ])
    assert all(r["checked"] is False and r["ok"] is None for r in sym_steps)

    # Wrong algebraic step should be flagged and blocked by validate_manim_params
    wrong = learn_registry.check_equation_steps_sympy([
        "(x + 1)^2 = x^2 + 1",
    ])
    assert wrong[0]["checked"] is True
    with pytest.raises(ValueError, match="SymPy"):
        learn_registry.validate_manim_params("equation_morph", {"steps": ["x^2 + 2*x + 1", "x^2 + 1"]})


def test_pca_computed_variance():
    res = pca_projection.compute_summary({"seed": 7, "n_points": 32})
    raw = pca_projection.compute_pca({"seed": 7, "n_points": 32})
    cov = np.cov(raw["X"].T)
    evals = np.sort(np.linalg.eigvalsh(cov))[::-1]
    expected_evr = float(evals[0] / evals.sum())
    assert abs(res["explained_variance_ratio"] - round(expected_evr, 5)) < 1e-6


def test_cache_key_determinism_and_variation():
    k1 = learn_manim.cache_key("linear_transform", {"matrix": [[2, 1], [1, 2]]}, quality="looks", fps=30)
    k2 = learn_manim.cache_key("linear_transform", {"matrix": [[2.0, 1.0], [1.0, 2.0]]}, quality="looks", fps=30)
    assert k1 == k2

    k_diff_mat = learn_manim.cache_key("linear_transform", {"matrix": [[3, 1], [1, 2]]}, quality="looks", fps=30)
    k_diff_q = learn_manim.cache_key("linear_transform", {"matrix": [[2, 1], [1, 2]]}, quality="delivery", fps=30)
    k_diff_sync = learn_manim.cache_key(
        "linear_transform", {"matrix": [[2, 1], [1, 2]]}, quality="looks", fps=30, beat_times={"transform_start": 1.8}
    )
    assert len({k1, k_diff_mat, k_diff_q, k_diff_sync}) == 4


def test_director_math2d_and_custom_manim_guard():
    brand = Brand(name="Cutroom Learn", facts=["Matrix [[2,1],[1,2]] has eigenvalues 3 and 1."])
    sb_custom = Storyboard(
        title="Custom guard",
        scenes=[
            {"type": "hook", "lines": ["Linear algebra"], "narration": "Learn linear algebra fast."},
            {"type": "manim", "template": "custom", "brief": "draw a torus", "narration": "Here is a spinning torus diagram."},
            {"type": "statement", "text": "Math is visual.", "narration": "Visual math makes ideas stick."},
        ],
    )
    probs = director.check(sb_custom, brand, "Learn linear algebra fast.", duration=12)
    assert any("custom" in p.lower() for p in probs)
    probs_allowed = director.check(sb_custom, brand, "Learn linear algebra fast.", duration=12, allow_custom=True)
    assert not any("restricted" in p.lower() for p in probs_allowed)

    sb_math = Storyboard(
        title="Bad sync beat",
        scenes=[
            {"type": "hook", "lines": ["Rotation matrix"], "narration": "What happens when we rotate space?"},
            {"type": "math2d", "template": "eigenvectors", "params": {"matrix": [[0, -1], [1, 0]]}, "sync": {"nonexistent": "rotate"}, "narration": "We rotate every vector around."},
            {"type": "statement", "text": "Real axes matter.", "narration": "Rotations have no real eigenvectors."},
        ],
    )
    m_probs = director.check(sb_math, brand, "rotate space vector real eigenvectors", duration=15)
    assert any("complex eigenvalues" in p for p in m_probs)
    assert any("unknown beat" in p for p in m_probs)
