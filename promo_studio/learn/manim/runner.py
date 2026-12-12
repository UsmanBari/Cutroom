"""Cache-aware runner and metadata reporter for parameterised math2d Manim templates."""
from __future__ import annotations

import hashlib
import importlib
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

from promo_studio.learn import registry as learn_registry
from promo_studio.learn.manim import _base, environment

ROOT = Path(__file__).resolve().parent.parent.parent.parent
RUNNER_VERSION = "v11"

TEMPLATE_MODULES = {
    "linear_transform": "promo_studio.learn.manim.linear_transform",
    "eigenvectors": "promo_studio.learn.manim.eigenvectors",
    "circle_to_ellipse": "promo_studio.learn.manim.circle_to_ellipse",
    "pca_projection": "promo_studio.learn.manim.pca_projection",
    "gradient_descent_2d": "promo_studio.learn.manim.gradient_descent_2d",
    "equation_morph": "promo_studio.learn.manim.equation_morph",
}

QUALITY_TO_MANIM_FLAG = {
    "draft": "-ql",
    "looks": "-qm",
    "delivery": "-qh",
}


def cache_key(
    template_id: str,
    params: dict[str, Any],
    *,
    W: int = 1080,
    H: int = 1920,
    fps: int = 30,
    quality: str = "looks",
    safe_zone: str = "full",
    has_caps: bool = True,
    beat_times: dict[str, float] | None = None,
    bg_color: str = _base.PALETTE["bg"],
    use_latex: bool | None = None,
) -> str:
    """Deterministic SHA-256 key covering all math2d inputs, quality, framing, and beat timings."""
    cleaned = learn_registry.validate_manim_params(template_id, params)
    norm_beats = {k: round(float(v), 3) for k, v in sorted((beat_times or {}).items())}
    payload = {
        "v": RUNNER_VERSION,
        "template": template_id,
        "params": cleaned,
        "W": int(W),
        "H": int(H),
        "fps": int(fps),
        "quality": quality,
        "safe_zone": safe_zone,
        "has_caps": bool(has_caps),
        "beat_times": norm_beats,
        "bg_color": bg_color,
        "latex": use_latex,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()[:24]


def compute_template_summary(template_id: str, params: dict[str, Any]) -> dict[str, Any]:
    """Run template numpy / sympy computation deterministically without spawning Manim."""
    cleaned = learn_registry.validate_manim_params(template_id, params)
    if template_id not in TEMPLATE_MODULES:
        raise KeyError(f"Unknown math2d template '{template_id}'")
    mod = importlib.import_module(TEMPLATE_MODULES[template_id])
    return mod.compute_summary(cleaned)


def render_math2d(
    template_id: str,
    params: dict[str, Any],
    dur: float,
    W: int,
    H: int,
    cache_dir: Path,
    *,
    fps: int = 30,
    quality: str = "looks",
    safe_zone: str = "full",
    has_caps: bool = True,
    beat_times: dict[str, float] | None = None,
    bg_color: str = _base.PALETTE["bg"],
    is_hook: bool = False,
    log: Callable[[str], None] = print,
    timeout: int = 300,
) -> tuple[Path, dict[str, Any]]:
    """Render (or return cached) portrait/landscape MP4 for a parameterised math2d template."""
    cleaned = learn_registry.validate_manim_params(template_id, params)
    mod = importlib.import_module(TEMPLATE_MODULES[template_id])
    summary = mod.compute_summary(cleaned)
    tex_status = environment.check_latex(log=log)
    has_latex = bool(tex_status["has_latex"])

    _base.apply_palette_for_bg(bg_color)
    bg_color = _base.PALETTE["bg"]

    # Round duration cleanly so slight jitter doesn't miss identical renders, keeping >= requested dur
    render_dur = round(float(dur), 2)
    norm_beats = {k: round(float(v), 3) for k, v in sorted((beat_times or {}).items())}
    h = hashlib.sha256(
        json.dumps(
            {
                "v": RUNNER_VERSION,
                "template": template_id,
                "params": cleaned,
                "dur": render_dur,
                "W": int(W),
                "H": int(H),
                "fps": int(fps),
                "quality": quality,
                "safe_zone": safe_zone,
                "has_caps": bool(has_caps),
                "beat_times": norm_beats,
                "bg_color": bg_color,
                "is_hook": bool(is_hook),
                "latex": has_latex,
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()[:24]

    cache_dir.mkdir(parents=True, exist_ok=True)
    cached = cache_dir / f"{template_id}_{h}.mp4"
    meta_path = cache_dir / f"{template_id}_{h}.json"
    if cached.exists():
        log(f"[math2d] cache hit {template_id} ({cached.name})")
        return cached, summary

    katex_map: dict[str, str] = {}
    if not has_latex and hasattr(mod, "required_katex"):
        items = mod.required_katex(cleaned)
        katex_map = environment.render_katex_batch(items, cache_dir, log=log)

    work = cache_dir / f"_work_{template_id}_{h}"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True, exist_ok=True)
    spec_path = work / "spec.json"
    media_dir = work / "media"
    spec_path.write_text(
        json.dumps(
            {
                "template": template_id,
                "params": cleaned,
                "total_dur": render_dur,
                "W": int(W),
                "H": int(H),
                "fps": int(fps),
                "quality": quality,
                "media_dir": str(media_dir),
                "manim_flag": QUALITY_TO_MANIM_FLAG.get(quality, "-qm"),
                "safe_zone": safe_zone,
                "has_caps": bool(has_caps),
                "beat_times": norm_beats,
                "has_latex": has_latex,
                "katex_map": katex_map,
                "bg_color": bg_color,
                "is_hook": bool(is_hook),
            },
            indent=1,
        ),
        encoding="utf-8",
    )

    log(f"[math2d] rendering {template_id} ({W}x{H} @ {fps}fps, quality={quality}, q={QUALITY_TO_MANIM_FLAG.get(quality, '-qm')})")
    proc = subprocess.run(
        [sys.executable, "-m", "promo_studio.learn.manim._exec", str(spec_path)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout).strip()
        raise RuntimeError(f"Manim math2d render failed for '{template_id}': {err}")

    mp4s = list(media_dir.rglob("clip.mp4"))
    if not mp4s:
        raise RuntimeError(f"Manim produced no clip.mp4 for '{template_id}'. stderr: {proc.stderr}")
    shutil.copy2(mp4s[0], cached)
    meta_path.write_text(json.dumps({"summary": summary, "tex_mode": tex_status["mode"]}, indent=1), encoding="utf-8")
    shutil.rmtree(work, ignore_errors=True)
    return cached, summary
