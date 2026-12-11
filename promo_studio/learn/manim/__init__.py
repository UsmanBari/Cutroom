"""Parameterised 3Blue1Brown-style Manim math2d template library and runner."""
from promo_studio.learn.manim.environment import check_latex, render_katex_batch
from promo_studio.learn.manim.runner import cache_key, compute_template_summary, render_math2d

__all__ = [
    "cache_key",
    "check_latex",
    "compute_template_summary",
    "render_katex_batch",
    "render_math2d",
]
