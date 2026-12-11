"""Manim math2d template: circle_to_ellipse (SVD)."""
from __future__ import annotations

import numpy as np
from manim import (
    ApplyMatrix,
    Arrow,
    Circle,
    Create,
    DOWN,
    FadeIn,
    RIGHT,
)

from promo_studio.learn.manim._base import (
    PALETTE,
    LearnMathScene,
    fmt_num,
    format_matrix_latex,
)


def compute_summary(params: dict) -> dict:
    mat = np.array(params["matrix"], dtype=float)
    _, S, _ = np.linalg.svd(mat)
    return {"singular_values": [round(float(S[0]), 6), round(float(S[1]), 6)]}


def required_katex(params: dict) -> list[tuple[str, str, bool]]:
    mat = np.array(params["matrix"], dtype=float)
    _, S, _ = np.linalg.svd(mat)
    return [
        (format_matrix_latex(params["matrix"], "M"), PALETTE["ink"], True),
        (rf"\sigma_1 = {fmt_num(float(S[0]))}", PALETTE["vec_a"], True),
        (rf"\sigma_2 = {fmt_num(float(S[1]))}", PALETTE["j_hat"], True),
    ]


class CircleToEllipseScene(LearnMathScene):
    def construct(self) -> None:
        params, band = self.setup_scene()
        mat = np.array(params["matrix"], dtype=float)
        U, S, Vt = np.linalg.svd(mat)
        s1, s2 = float(S[0]), float(S[1])
        v1, v2 = Vt[0], Vt[1]
        u1, u2 = U[:, 0], U[:, 1]
        show_svd = bool(params.get("show_svd", True))

        grid_r = min(6, max(4, int(np.ceil(max(s1, 2.0) + 1.2))))
        plane = self.build_plane(band, x_range=(-grid_r, grid_r, 1), y_range=(-grid_r, grid_r, 1))
        origin = plane.c2p(0, 0)
        plane.prepare_for_nonlinear_transform()

        unit_len = float(np.linalg.norm(plane.c2p(1, 0) - origin))
        circ = Circle(radius=unit_len, color=PALETTE["i_hat"], stroke_width=4.5, fill_color=PALETTE["i_hat"], fill_opacity=0.14)
        circ.move_to(origin)

        a1 = Arrow(origin, plane.c2p(float(v1[0]), float(v1[1])), buff=0, color=PALETTE["vec_a"], stroke_width=5.5, max_tip_length_to_length_ratio=0.18)
        a2 = Arrow(origin, plane.c2p(float(v2[0]), float(v2[1])), buff=0, color=PALETTE["j_hat"], stroke_width=5.5, max_tip_length_to_length_ratio=0.18)

        ta1_end = plane.c2p(float(s1 * u1[0]), float(s1 * u1[1]))
        ta2_end = plane.c2p(float(s2 * u2[0]), float(s2 * u2[1]))
        ta1 = Arrow(origin, ta1_end, buff=0, color=PALETTE["vec_a"], stroke_width=6.0, max_tip_length_to_length_ratio=0.13)
        ta2 = Arrow(origin, ta2_end, buff=0, color=PALETTE["j_hat"], stroke_width=6.0, max_tip_length_to_length_ratio=0.15)

        top_card = self.add_top_card(band)
        card_left = top_card.get_left()[0] + 0.36
        card_right = top_card.get_right()[0] - 0.36
        card_cy = top_card.get_center()[1]
        col_gap = 0.45

        mat_tex = self.make_tex(format_matrix_latex(params["matrix"], "M"), color=PALETTE["ink"], target_h=1.22, max_w=band.width * 0.38)
        mat_tex.move_to(np.array([card_left + mat_tex.width * 0.5, card_cy, 0.0]))
        right_col_w = max(2.0, card_right - (mat_tex.get_right()[0] + col_gap))

        self.add(plane)
        self.add_clip_masks(band)
        self.add(top_card, mat_tex)
        init_anims = [Create(circ)]
        if show_svd:
            init_anims += [Create(a1), Create(a2)]
        self.play_timed(*init_anims, run_time=0.80)

        self.wait_for_beat("transform_start", default_at=1.4)
        tr = [ApplyMatrix(mat, plane, about_point=origin), ApplyMatrix(mat, circ, about_point=origin)]
        if show_svd:
            sign1 = 1.0 if float(np.dot(mat @ v1, s1 * u1)) >= 0 else -1.0
            sign2 = 1.0 if float(np.dot(mat @ v2, s2 * u2)) >= 0 else -1.0
            tp1 = self.clip_point_in_plot(plane.c2p(float(sign1 * s1 * u1[0]), float(sign1 * s1 * u1[1])), origin, band)
            tp2 = self.clip_point_in_plot(plane.c2p(float(sign2 * s2 * u2[0]), float(sign2 * s2 * u2[1])), origin, band)
            ta1_signed = Arrow(origin, tp1, buff=0, color=PALETTE["vec_a"], stroke_width=7.5, max_tip_length_to_length_ratio=0.14)
            ta2_signed = Arrow(origin, tp2, buff=0, color=PALETTE["j_hat"], stroke_width=7.5, max_tip_length_to_length_ratio=0.16)
            tr += [a1.animate.become(ta1_signed), a2.animate.become(ta2_signed)]
        self.play_timed(*tr, run_time=1.8)

        if show_svd:
            self.wait_for_beat("show_axes", default_at=3.5)
            s1_tex = self.make_tex(rf"\sigma_1 = {fmt_num(s1)}", color=PALETTE["vec_a"], target_h=0.58, max_w=right_col_w)
            s2_tex = self.make_tex(rf"\sigma_2 = {fmt_num(s2)}", color=PALETTE["j_hat"], target_h=0.58, max_w=right_col_w)
            s1_tex.move_to(np.array([card_right - s1_tex.width * 0.5, card_cy + 0.44, 0.0]))
            s2_tex.move_to(np.array([card_right - s2_tex.width * 0.5, card_cy - 0.44, 0.0]))
            self.play_timed(FadeIn(s1_tex), FadeIn(s2_tex), run_time=0.65)

        self.wait_for_beat("end", default_at=self._total_dur)
        self.finish_hold()
