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
    "bg": "#0B1220",
    "grid_major": "#284B7A",
    "grid_minor": "#162B49",
    "axis": "#9BB5D6",
    "i_hat": "#F2C94C",
    "j_hat": "#3BC9DB",
    "vec_a": "#F2C94C",
    "vec_b": "#3BC9DB",
    "accent": "#F2C94C",
    "teal": "#3BC9DB",
    "coral": "#FF6B6B",
    "ink": "#F4F7FA",
    "muted": "#9BB0C9",
    "panel": "#101B2E",
}

PALETTE_LIGHT = {
    "bg": "#FFFDF7",
    "grid_major": "#9FBBE0",
    "grid_minor": "#DAE7F6",
    "axis": "#334155",
    "i_hat": "#D97706",
    "j_hat": "#0284C7",
    "vec_a": "#2563EB",
    "vec_b": "#0D9488",
    "accent": "#C2410C",
    "teal": "#0284C7",
    "coral": "#E11D48",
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
    payload = json.dumps({"v": 2, "latex": latex, "color": color, "display": display}, sort_keys=True)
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
    plot_top: float = 0.0


def compute_band(W: int, H: int, safe_zone: str = "full", has_caps: bool = True) -> FrameBand:
    fw = float(config.frame_width)
    fh = float(config.frame_height)
    px_to_fx = fw / W
    px_to_fy = fh / H

    if H > W:  # Portrait 1080x1920: fill ~1000 px width across top_card + subject bands
        sx, sy = W / 1080.0, H / 1920.0
        ml, mr = 40 * sx, 40 * sx
        if safe_zone == "social":
            top_px = 190 * sy
            bot_px = (1260 if has_caps else 1480) * sy
        else:
            top_px = 165 * sy
            bot_px = (1505 if has_caps else 1740) * sy
    else:  # Landscape / square
        ml, mr = 72.0 * (W / 1920.0), 72.0 * (W / 1920.0)
        top_px = 72.0 * (H / 1080.0)
        bot_px = (H - (200.0 if has_caps else 90.0) * (H / 1080.0))

    left_x = (ml / W - 0.5) * fw
    right_x = ((W - mr) / W - 0.5) * fw
    top_y = (0.5 - top_px / H) * fh
    bottom_y = (0.5 - bot_px / H) * fh
    width = right_x - left_x
    height = top_y - bottom_y
    center_x = 0.5 * (left_x + right_x)
    center_y = 0.5 * (top_y + bottom_y)

    header_h = min(3.10, height * 0.28)
    header_y = top_y - header_h * 0.50
    gap = 0.16
    plot_top = top_y - header_h - gap
    plot_h = max(4.2, plot_top - bottom_y)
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
        plot_top=plot_top,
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
        # After tight PNG cropping, 1 Manim unit = 120 px at 1080 width -> >= 0.42 = >= 50 px real ink height.
        min_h = 0.50 if display else 0.42
        target_h = max(min_h, float(target_h))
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
                mob = Text(latex.replace("\\", ""), color=color, font_size=46)
                if mob.height > 0:
                    mob.scale(target_h / mob.height)
        if max_w and mob.width > max_w:
            mob.scale(max_w / mob.width)
        mob.set_z_index(10)
        return mob

    def make_label(self, text: str, color: str | None = None, font_size: float = 42, max_w: float | None = None) -> Text:
        color = color or PALETTE["muted"]
        font_size = max(40.0, float(font_size))
        lbl = Text(text, color=color, font="Schibsted Grotesk", font_size=font_size)
        if lbl.height > 0 and lbl.height < 0.41:  # >= 49.2 px at 1080 width
            lbl.scale(0.41 / lbl.height)
        if max_w and lbl.width > max_w:
            lbl.scale(max_w / lbl.width)
        lbl.set_z_index(10)
        return lbl

    def add_clip_masks(self, band: FrameBand | None = None, show_border: bool = True) -> list[Mobject]:
        """Opaque background masks outside the plot rectangle so warped grid/axes NEVER bleed off-screen or into the header card."""
        from manim import Rectangle, RoundedRectangle

        b = band or self._band
        fw = float(config.frame_width)
        fh = float(config.frame_height)
        half_w, half_h = fw * 0.5, fh * 0.5
        ptop = b.plot_top if b.plot_top else (b.plot_y + b.plot_h * 0.5)
        pbot = b.bottom_y
        pleft = b.left_x
        pright = b.right_x
        masks: list[Mobject] = []

        def _rect(w: float, h: float, cx: float, cy: float) -> Rectangle:
            r = Rectangle(width=max(0.05, w), height=max(0.05, h), fill_color=PALETTE["bg"], fill_opacity=1.0, stroke_width=0)
            r.move_to(np.array([cx, cy, 0.0]))
            r.set_z_index(4)
            return r

        # Top mask from plot_top up to top of frame, bottom mask from pbot down, left/right side strips
        if half_h - ptop > 0.01:
            masks.append(_rect(fw + 0.4, (half_h - ptop) + 0.3, 0.0, 0.5 * (half_h + ptop) + 0.1))
        if pbot + half_h > 0.01:
            masks.append(_rect(fw + 0.4, (pbot + half_h) + 0.3, 0.0, 0.5 * (pbot - half_h) - 0.1))
        if pleft + half_w > 0.01:
            masks.append(_rect((pleft + half_w) + 0.3, fh + 0.4, 0.5 * (pleft - half_w) - 0.1, 0.0))
        if half_w - pright > 0.01:
            masks.append(_rect((half_w - pright) + 0.3, fh + 0.4, 0.5 * (half_w + pright) + 0.1, 0.0))
        if show_border:
            frame_rect = RoundedRectangle(
                width=max(0.5, pright - pleft),
                height=max(0.5, ptop - pbot),
                corner_radius=0.14,
                stroke_color=PALETTE["grid_major"],
                stroke_width=1.8,
                stroke_opacity=0.65,
                fill_opacity=0.0,
            )
            frame_rect.move_to(np.array([0.5 * (pleft + pright), 0.5 * (ptop + pbot), 0.0]))
            frame_rect.set_z_index(5)
            masks.append(frame_rect)
        self.add(*masks)
        return masks

    def add_top_card(self, band: FrameBand | None = None, pad_x: float = 0.02, pad_y: float = 0.08) -> Mobject:
        """Unified full-width rounded top card anchored cleanly inside band.header (replaces scattered tiny corner chips)."""
        from manim import RoundedRectangle

        b = band or self._band
        card = RoundedRectangle(
            width=max(2.0, b.width - pad_x * 2),
            height=max(1.2, b.header_h - pad_y * 2),
            corner_radius=0.22,
            fill_color=PALETTE["panel"],
            fill_opacity=0.94,
            stroke_color=PALETTE["grid_major"],
            stroke_width=2.0,
            stroke_opacity=0.82,
        )
        card.move_to(np.array([b.center_x, b.header_y, 0.0]))
        card.set_z_index(6)
        return card

    def clip_point_in_plot(self, pt: np.ndarray, origin: np.ndarray, band: FrameBand | None = None, pad: float = 0.24) -> np.ndarray:
        """Intersect ray from `origin` toward `pt` with padded plot rectangle so arrows always end inside the band."""
        b = band or self._band
        ptop = (b.plot_top if b.plot_top else (b.plot_y + b.plot_h * 0.5)) - pad
        pbot = b.bottom_y + pad
        pleft = b.left_x + pad
        pright = b.right_x - pad
        dx = float(pt[0] - origin[0])
        dy = float(pt[1] - origin[1])
        t_max = 1.0
        if dx > 1e-6:
            t_max = min(t_max, (pright - origin[0]) / dx)
        elif dx < -1e-6:
            t_max = min(t_max, (pleft - origin[0]) / dx)
        if dy > 1e-6:
            t_max = min(t_max, (ptop - origin[1]) / dy)
        elif dy < -1e-6:
            t_max = min(t_max, (pbot - origin[1]) / dy)
        t_max = max(0.05, t_max)
        return np.array([origin[0] + t_max * dx, origin[1] + t_max * dy, 0.0])

    def clip_line_to_plot(self, p0: np.ndarray, p1: np.ndarray, band: FrameBand | None = None, pad: float = 0.10) -> tuple[np.ndarray, np.ndarray]:
        """Extend or clip symmetric line segment through origin cleanly to plot boundaries."""
        b = band or self._band
        mid = 0.5 * (p0 + p1)
        a = self.clip_point_in_plot(p0, mid, b, pad=pad)
        c = self.clip_point_in_plot(p1, mid, b, pad=pad)
        return a, c

    def clamp_in_band(self, mob: Mobject, band: FrameBand | None = None, pad_x: float = 0.14, pad_y: float = 0.16) -> Mobject:
        b = band or self._band
        dx, dy = 0.0, 0.0
        if mob.get_left()[0] < b.left_x + pad_x:
            dx = (b.left_x + pad_x) - mob.get_left()[0]
        elif mob.get_right()[0] > b.right_x - pad_x:
            dx = (b.right_x - pad_x) - mob.get_right()[0]
        if mob.get_top()[1] > b.top_y - pad_y:
            dy = (b.top_y - pad_y) - mob.get_top()[1]
        elif mob.get_bottom()[1] < b.bottom_y + pad_y:
            dy = (b.bottom_y + pad_y) - mob.get_bottom()[1]
        if dx or dy:
            mob.shift(np.array([dx, dy, 0.0]))
        return mob

    def build_plane(
        self,
        band: FrameBand,
        x_range: tuple[float, float, float] = (-4, 4, 1),
        y_range: tuple[float, float, float] = (-4, 4, 1),
    ) -> NumberPlane:
        span_x = float(x_range[1] - x_range[0])
        span_y = float(y_range[1] - y_range[0])
        side = min(band.width * 0.97, band.plot_h * 0.96)
        plane = NumberPlane(
            x_range=list(x_range),
            y_range=list(y_range),
            x_length=side * (span_x / max(span_x, span_y)),
            y_length=side * (span_y / max(span_x, span_y)),
            background_line_style={
                "stroke_color": PALETTE["grid_major"],
                "stroke_width": 2.4,
                "stroke_opacity": 0.78,
            },
            faded_line_style={
                "stroke_color": PALETTE["grid_minor"],
                "stroke_width": 1.0,
                "stroke_opacity": 0.45,
            },
            faded_line_ratio=2,
            axis_config={
                "stroke_color": PALETTE["axis"],
                "stroke_width": 2.4,
                "include_tip": False,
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
