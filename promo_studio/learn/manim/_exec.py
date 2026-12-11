"""Subprocess driver run inside Manim render subprocess for math2d templates."""
from __future__ import annotations

import importlib
import json
import os
import sys
from pathlib import Path

from manim import config, tempconfig

ROOT = Path(__file__).resolve().parent.parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SCENE_MAP = {
    "linear_transform": ("promo_studio.learn.manim.linear_transform", "LinearTransformScene"),
    "eigenvectors": ("promo_studio.learn.manim.eigenvectors", "EigenvectorsScene"),
    "circle_to_ellipse": ("promo_studio.learn.manim.circle_to_ellipse", "CircleToEllipseScene"),
    "pca_projection": ("promo_studio.learn.manim.pca_projection", "PcaProjectionScene"),
    "gradient_descent_2d": ("promo_studio.learn.manim.gradient_descent_2d", "GradientDescent2dScene"),
    "equation_morph": ("promo_studio.learn.manim.equation_morph", "EquationMorphScene"),
}


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("Usage: python -m promo_studio.learn.manim._exec <spec.json>", file=sys.stderr)
        return 2
    spec_path = Path(argv[1]).resolve()
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    template_id = spec["template"]
    W = int(spec["W"])
    H = int(spec["H"])
    fps = int(spec["fps"])
    quality = str(spec.get("quality", "looks"))
    media_dir = Path(spec["media_dir"])
    os.environ["CUTROOM_MATH2D_SPEC"] = str(spec_path)
    from promo_studio.learn.manim import _base

    _base.apply_palette_for_bg(str(spec.get("bg_color") or _base.PALETTE["bg"]))

    mod_name, cls_name = SCENE_MAP[template_id]
    mod = importlib.import_module(mod_name)
    scene_cls = getattr(mod, cls_name)

    fh = 16.0 if H > W else 9.0
    fw = fh * (W / H)
    q_map = {"draft": "low_quality", "looks": "medium_quality", "delivery": "high_quality"}
    pw = max(360, W // 2) if quality == "draft" else W
    ph = max(640, H // 2) if quality == "draft" else H

    # Set quality preset first, then override exact portrait dimensions/frame coordinates
    # so Manim's quality preset never clobbers pixel_width/pixel_height back to 16:9 landscape.
    with tempconfig({"quality": q_map.get(quality, "medium_quality")}):
        with tempconfig({
            "pixel_width": pw,
            "pixel_height": ph,
            "frame_rate": fps,
            "frame_width": fw,
            "frame_height": fh,
            "media_dir": str(media_dir),
            "output_file": "clip",
            "disable_caching": True,
            "verbosity": "WARNING",
        }):
            scene = scene_cls()
            scene.render()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
