"""Manim math2d template: linear_transform."""
from __future__ import annotations

import numpy as np
from manim import (
    ApplyMatrix,
    Arrow,
    Create,
    DOWN,
    FadeIn,
    Group,
    NumberPlane,
    Polygon,
    RIGHT,
    LEFT,
    UP,
    VGroup,
    Write,
)

from promo_studio.learn.manim._base import (
    PALETTE,
    LearnMathScene,
    fmt_num,
    format_matrix_latex,
)


def compute_summary(params: dict) -> dict:
    mat = np.array(params["matrix"], dtype=float)
    det = float(np.linalg.det(mat))
    return {"det": round(det, 6)}


def required_katex(params: dict) -> list[tuple[str, str, bool]]:
    mat = params["matrix"]
    det = float(np.linalg.det(np.array(mat, dtype=float)))
    items = [
        (format_matrix_latex(mat, "A"), PALETTE["ink"], True),
        (r"\hat{i}", PALETTE["i_hat"], False),
        (r"\hat{j}", PALETTE["j_hat"], False),
    ]
    if params.get("show_determinant", True):
        items.append((rf"\det(A) = {fmt_num(det)}", PALETTE["accent"], True))
    return items


class LinearTransformScene(LearnMathScene):
    def construct(self) -> None:
        params, band = self.setup_scene()
        mat = np.array(params["matrix"], dtype=float)
        r = int(params.get("grid_range", 4))
        show_det = bool(params.get("show_determinant", True))
        det_val = float(np.linalg.det(mat))

        # Background fixed reference plane
        side_len = min(band.width * 0.97, band.plot_h * 0.96)
        ref_plane = NumberPlane(
            x_range=[-r, r, 1],
            y_range=[-r, r, 1],
            x_length=side_len,
            y_length=side_len,
            background_line_style={"stroke_color": PALETTE["grid_minor"], "stroke_width": 1.2, "stroke_opacity": 0.40},
            faded_line_ratio=1,
            axis_config={"stroke_color": PALETTE["axis"], "stroke_width": 1.4, "stroke_opacity": 0.40, "include_tip": False},
        )
        ref_plane.move_to(np.array([band.center_x, band.plot_y, 0.0]))
        plane = self.build_plane(band, x_range=(-r, r, 1), y_range=(-r, r, 1))
        origin = plane.c2p(0, 0)

        i_end = plane.c2p(1, 0)
        j_end = plane.c2p(0, 1)
        i_vec = Arrow(origin, i_end, buff=0, color=PALETTE["i_hat"], stroke_width=7.5, max_tip_length_to_length_ratio=0.22)
        j_vec = Arrow(origin, j_end, buff=0, color=PALETTE["j_hat"], stroke_width=7.5, max_tip_length_to_length_ratio=0.22)

        # Target basis after matrix A = [[a, b], [c, d]]
        ti_pt = plane.c2p(float(mat[0, 0]), float(mat[1, 0]))
        tj_pt = plane.c2p(float(mat[0, 1]), float(mat[1, 1]))
        ti_vec = Arrow(origin, ti_pt, buff=0, color=PALETTE["i_hat"], stroke_width=8.0, max_tip_length_to_length_ratio=0.15)
        tj_vec = Arrow(origin, tj_pt, buff=0, color=PALETTE["j_hat"], stroke_width=8.0, max_tip_length_to_length_ratio=0.15)

        unit_sq = None
        if show_det:
            pts = [plane.c2p(0, 0), plane.c2p(1, 0), plane.c2p(1, 1), plane.c2p(0, 1)]
            unit_sq = Polygon(*pts, color=PALETTE["i_hat"], fill_color=PALETTE["i_hat"], fill_opacity=0.22, stroke_width=3.0)

        mat_tex = self.make_tex(format_matrix_latex(params["matrix"], "A"), color=PALETTE["ink"], target_h=1.42, max_w=band.width * 0.52)
        mat_tex.move_to(np.array([band.left_x + mat_tex.width * 0.5 + 0.22, band.header_y + 0.22, 0.0]))
        self.clamp_in_band(mat_tex, band)
        mat_bg = self.add_badge(mat_tex, pad=0.16)

        i_lbl = self.make_tex(r"\hat{i}", color=PALETTE["i_hat"], target_h=0.58, display=False)
        j_lbl = self.make_tex(r"\hat{j}", color=PALETTE["j_hat"], target_h=0.58, display=False)
        i_lbl.next_to(i_vec.get_end(), DOWN + RIGHT * 0.3, buff=0.12)
        j_lbl.next_to(j_vec.get_end(), UP * 0.4 + LEFT * 0.3, buff=0.12)

        # Frame 0 is NEVER blank: grid and matrix badge appear immediately
        self.add(ref_plane, plane, mat_bg, mat_tex)
        anims = [Create(i_vec), Create(j_vec), FadeIn(i_lbl), FadeIn(j_lbl)]
        if unit_sq is not None:
            anims.append(FadeIn(unit_sq))
        self.play_timed(*anims, run_time=0.8)

        # Beat 1: transform_start
        self.wait_for_beat("transform_start", default_at=1.4)
        plane.prepare_for_nonlinear_transform()
        tr_anims = [
            ApplyMatrix(mat, plane, about_point=origin),
            i_vec.animate.become(ti_vec),
            j_vec.animate.become(tj_vec),
            i_lbl.animate.next_to(ti_pt, RIGHT * 0.4 + DOWN * 0.2, buff=0.12),
            j_lbl.animate.next_to(tj_pt, UP * 0.4 + LEFT * 0.2, buff=0.12),
        ]
        if unit_sq is not None:
            tr_anims.append(ApplyMatrix(mat, unit_sq, about_point=origin))
        self.play_timed(*tr_anims, run_time=1.8)

        # Beat 2: show_det
        if show_det:
            self.wait_for_beat("show_det", default_at=3.5)
            det_tex = self.make_tex(
                rf"\det(A) = {fmt_num(det_val)}",
                color=PALETTE["accent"],
                target_h=0.86,
                max_w=band.width * 0.44,
            )
            det_tex.move_to(np.array([band.right_x - det_tex.width * 0.5 - 0.22, band.header_y + 0.20, 0.0]))
            self.clamp_in_band(det_tex, band)
            det_bg = self.add_badge(det_tex, pad=0.12)
            self.play_timed(FadeIn(det_bg), FadeIn(det_tex), run_time=0.65)

        self.wait_for_beat("end", default_at=self._total_dur)
        self.finish_hold()
