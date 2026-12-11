"""Shared 3Blue1Brown-style Manim base scene, band geometry, KaTeX fallback, and beat sync."""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from typing import Any

import numpy as np
from manim import (
    BLACK,
    DOWN,
    LEFT,
    RIGHT,
    UP,
    Animation,
    BackgroundRectangle,
    FadeIn,
    FadeOut,
    FadeTransform,
    ImageMobject,
    MathTex,
    Mobject,
    NumberPlane,
    Scene,
    Text,
    VGroup,
    config,
)

PALETTE_DARK = {
    "bg": "#151D36",
    "grid_major": "#2F4E85",
    "grid_minor": "#1E3158",
    "axis": "#A5BEE0",
    "i_hat": "#FFB703",
    "j_hat": "#00E5FF",
    "vec_a": "#FF4D6D",
    "vec_b": "#2EC4B6",
    "accent": "#FFB703",
    "teal": "#00E5FF",
    "ink": "#F8FAFC",
    "muted": "#A3B8D8",
    "panel": "#1C2747",
}

PALETTE_LIGHT = {
    "bg": "#FFFDF7",
    "grid_major": "#BDD0EA",
    "grid_minor": "#E2ECF7",
    "axis": "#475569",
    "i_hat": "#E85D04",
    "j_hat": "#2563EB",
    "vec_a": "#E11D48",
    "vec_b": "#059669",
    "accent": "#D97706",
    "teal": "#0284C7",
    "ink": "#0F172A",
    "muted": "#475569",
    "panel": "#FFFFFF",
}

PALETTE = dict(PALETTE_DARK)


def is_dark_hex(hex_color: str) -> bool:
    s = hex_color.lstrip("#")
    if len(s) != 6:
        return True
    r, g, b = int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
    return (0.299 * r + 0.587 * g + 0.114 * b) < 128


def palette_for_bg(bg_color: str) -> dict[str, str]:
    base = dict(PALETTE_DARK if is_dark_hex(bg_color) else PALETTE_LIGHT)
    if bg_color and bg_color.startswith("#") and len(bg_color) == 7:
        base["bg"] = bg_color
    return base


def apply_palette_for_bg(bg_color: str) -> dict[str, str]:
    pal = palette_for_bg(bg_color)
    PALETTE.clear()
    PALETTE.update(pal)
    return PALETTE


def _katex_asset_key(latex: str, color: str = "#F4F7FA", display: bool = True) -> str:
    payload = json.dumps({"latex": latex, "color": color, "display": display}, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:20]


@dataclass
class FrameBand:
    """Usable Manim frame coordinates staying clear of captions and social UI."""
    center_x: float
    center_y: float
    width: float
    height: float
    header_y: float
    header_h: float
    plot_y: float
    plot_h: float
    left_x: float
    right_x: float
    top_y: float
    bottom_y: float


def compute_band(W: int, H: int, safe_zone: str = "full", has_caps: bool = True) -> FrameBand:
    fw = float(config.frame_width)
    fh = float(config.frame_height)
    px_to_fx = fw / W
    px_to_fy = fh / H

    if H > W:  # Portrait 1080x1920
        sx, sy = W / 1080.0, H / 1920.0
        if safe_zone == "social":
            ml, mr = 96 * sx, 168 * sx
            top_px = 220 * sy
            bot_px = (1250 if has_caps else 1500) * sy
        else:
            ml, mr = 72 * sx, 72 * sx
            top_px = 180 * sy
            bot_px = (1505 if has_caps else 1740) * sy
    else:  # Landscape / square
        ml, mr = 100.0 * (W / 1920.0), 100.0 * (W / 1920.0)
        top_px = 80.0 * (H / 1080.0)
        bot_px = (H - (210.0 if has_caps else 96.0) * (H / 1080.0))

    left_x = (ml / W - 0.5) * fw
    right_x = ((W - mr) / W - 0.5) * fw
    top_y = (0.5 - top_px / H) * fh
    bottom_y = (0.5 - bot_px / H) * fh
    width = right_x - left_x
    height = top_y - bottom_y
    center_x = 0.5 * (left_x + right_x)
    center_y = 0.5 * (top_y + bottom_y)

    header_h = min(2.35, height * 0.24)
    header_y = top_y - header_h * 0.5
    gap = 0.28
    plot_top = top_y - header_h - gap
    plot_h = max(3.5, plot_top - bottom_y)
    plot_y = 0.5 * (plot_top + bottom_y)

    return FrameBand(
        center_x=center_x,
        center_y=center_y,
        width=width,
        height=height,
        header_y=header_y,
        header_h=header_h,
        plot_y=plot_y,
        plot_h=plot_h,
        left_x=left_x,
        right_x=right_x,
        top_y=top_y,
        bottom_y=bottom_y,
    )


class LearnMathScene(Scene):
    """Base Scene configured from JSON spec exported by runner.py."""

    def load_spec(self) -> dict[str, Any]:
        spec_path = os.environ.get("CUTROOM_MATH2D_SPEC")
        if not spec_path:
            return {"params": {}, "beat_times": {}, "total_dur": 8.0, "safe_zone": "full", "has_caps": True}
        with open(spec_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def setup_scene(self) -> tuple[dict[str, Any], FrameBand]:
        self._spec = self.load_spec()
        self._params = dict(self._spec.get("params") or {})
        self._beat_times: dict[str, float] = dict(self._spec.get("beat_times") or {})
        self._total_dur = float(self._spec.get("total_dur", 8.0))
        self._has_latex = bool(self._spec.get("has_latex", False))
        self._katex_map: dict[str, str] = dict(self._spec.get("katex_map") or {})
        self._t = 0.0

        bg = str(self._spec.get("bg_color") or PALETTE["bg"])
        apply_palette_for_bg(bg)
        self.camera.background_color = PALETTE["bg"]

        band = compute_band(
            int(config.pixel_width),
            int(config.pixel_height),
            safe_zone=str(self._spec.get("safe_zone", "full")),
            has_caps=bool(self._spec.get("has_caps", True)),
        )
        self._band = band
        return self._params, band

    def play_timed(self, *anims: Animation, run_time: float = 1.0, **kw) -> None:
        self.play(*anims, run_time=run_time, **kw)
        self._t += float(run_time)

    def wait_timed(self, duration: float) -> None:
        if duration > 0.02:
            self.wait(duration)
            self._t += float(duration)

    def wait_for_beat(self, beat: str, default_at: float) -> None:
        target = float(self._beat_times.get(beat, default_at))
        if target > self._t + 0.04:
            self.wait_timed(target - self._t)

    def finish_hold(self) -> None:
        rem = self._total_dur - self._t
        if rem > 0.04:
            self.wait_timed(rem)

    def make_tex(
        self,
        latex: str,
        color: str | None = None,
        target_h: float = 0.72,
        max_w: float | None = None,
        display: bool = True,
        substrings_to_isolate: list[str] | None = None,
    ) -> Mobject:
        color = color or PALETTE["ink"]
        if self._has_latex:
            kw: dict[str, Any] = {}
            if substrings_to_isolate:
                kw["substrings_to_isolate"] = substrings_to_isolate
            mob: Mobject = MathTex(latex, color=color, **kw)
            if mob.height > 0:
                mob.scale(target_h / mob.height)
        else:
            key = _katex_asset_key(latex, color, display)
            png = self._katex_map.get(key)
            if png and os.path.exists(png):
                mob = ImageMobject(png)
                mob.height = target_h
            else:
                mob = Text(latex.replace("\\", ""), color=color, font_size=36)
                if mob.height > 0:
                    mob.scale(target_h / mob.height)
        if max_w and mob.width > max_w:
            mob.scale(max_w / mob.width)
        mob.set_z_index(10)
        return mob

    def make_label(self, text: str, color: str | None = None, font_size: float = 28, max_w: float | None = None) -> Text:
        color = color or PALETTE["muted"]
        lbl = Text(text, color=color, font="Schibsted Grotesk", font_size=font_size)
        if max_w and lbl.width > max_w:
            lbl.scale(max_w / lbl.width)
        lbl.set_z_index(10)
        return lbl

    def build_plane(
        self,
        band: FrameBand,
        x_range: tuple[float, float, float] = (-4, 4, 1),
        y_range: tuple[float, float, float] = (-4, 4, 1),
    ) -> NumberPlane:
        span_x = float(x_range[1] - x_range[0])
        span_y = float(y_range[1] - y_range[0])
        side = min(band.width * 0.92, band.plot_h * 0.92)
        plane = NumberPlane(
            x_range=list(x_range),
            y_range=list(y_range),
            x_length=side * (span_x / max(span_x, span_y)),
            y_length=side * (span_y / max(span_x, span_y)),
            background_line_style={
                "stroke_color": PALETTE["grid_major"],
                "stroke_width": 2.0,
                "stroke_opacity": 0.72,
            },
            faded_line_style={
                "stroke_color": PALETTE["grid_minor"],
                "stroke_width": 1.0,
                "stroke_opacity": 0.45,
            },
            faded_line_ratio=2,
            axis_config={
                "stroke_color": PALETTE["axis"],
                "stroke_width": 2.5,
                "include_tip": True,
                "tip_length": 0.16,
            },
        )
        plane.move_to(np.array([band.center_x, band.plot_y, 0.0]))
        plane.set_z_index(-5)
        return plane

    def add_badge(self, mob: Mobject, pad: float = 0.14) -> VGroup | Mobject:
        bg = BackgroundRectangle(
            mob,
            color=PALETTE["panel"],
            fill_opacity=0.88,
            stroke_color=PALETTE["grid_major"],
            stroke_width=1.2,
            stroke_opacity=0.75,
            corner_radius=0.08,
            buff=pad,
        )
        bg.set_z_index(5)
        mob.set_z_index(10)
        return bg

    def fade_swap(self, old_mob: Mobject, new_mob: Mobject, run_time: float = 0.75) -> None:
        if self._has_latex and isinstance(old_mob, MathTex) and isinstance(new_mob, MathTex):
            from manim import TransformMatchingTex
            self.play_timed(TransformMatchingTex(old_mob, new_mob), run_time=run_time)
        else:
            self.play_timed(FadeTransform(old_mob, new_mob), run_time=run_time)


def fmt_num(v: float) -> str:
    if abs(v - round(v)) < 1e-3:
        return str(int(round(v)))
    return f"{v:.2f}".rstrip("0").rstrip(".")


def format_matrix_latex(M: list[list[float]], name: str = "A") -> str:
    a, b = fmt_num(M[0][0]), fmt_num(M[0][1])
    c, d = fmt_num(M[1][0]), fmt_num(M[1][1])
    body = rf"\begin{{bmatrix}} {a} & {b} \\ {c} & {d} \end{{bmatrix}}"
    return f"{name} = {body}" if name else body
