"""Manim math2d template: eigenvectors (clipped to plot band, ONE large top equation card)."""
from __future__ import annotations

import numpy as np
from manim import (
    ApplyMatrix,
    Arrow,
    Create,
    DashedLine,
    DOWN,
    FadeIn,
    FadeOut,
    RIGHT,
)

from promo_studio.learn.manim._base import (
    PALETTE,
    LearnMathScene,
    fmt_num,
    format_matrix_latex,
)

DERIVATION_STEPS = (
    r"A\vec{v} = \lambda\vec{v}",
    r"(A - \lambda I)\vec{v} = \vec{0}",
    r"\det(A - \lambda I) = 0",
)


def compute_eigen(matrix: list[list[float]]) -> tuple[np.ndarray, np.ndarray]:
    mat = np.array(matrix, dtype=float)
    vals, vecs = np.linalg.eig(mat)
    if np.max(np.abs(vals.imag)) > 1e-6:
        raise ValueError(
            f"Matrix {matrix} has complex eigenvalues ({vals.tolist()}); "
            "'eigenvectors' refuses complex eigenvalues."
        )
    rvals = np.real(vals)
    rvecs = np.real(vecs)
    order = np.argsort(-np.abs(rvals))
    return rvals[order], rvecs[:, order]


def compute_summary(params: dict) -> dict:
    vals, vecs = compute_eigen(params["matrix"])
    return {
        "eigenvalues": [round(float(v), 6) for v in vals],
        "eigenvectors": [[round(float(vecs[0, i]), 6), round(float(vecs[1, i]), 6)] for i in range(2)],
    }


def required_katex(params: dict) -> list[tuple[str, str, bool]]:
    vals, _ = compute_eigen(params["matrix"])
    l1, l2 = float(vals[0]), float(vals[1])
    items = [
        (format_matrix_latex(params["matrix"], "A"), PALETTE["ink"], True),
        (rf"\lambda_1 = {fmt_num(l1)}", PALETTE["vec_a"], True),
        (rf"\lambda_2 = {fmt_num(l2)}", PALETTE["vec_b"], True),
    ]
    for st in DERIVATION_STEPS:
        items.append((st, PALETTE["accent"], True))
    return items


class EigenvectorsScene(LearnMathScene):
    def construct(self) -> None:
        params, band = self.setup_scene()
        mat = np.array(params["matrix"], dtype=float)
        vals, vecs = compute_eigen(params["matrix"])
        l1, l2 = float(vals[0]), float(vals[1])
        v1, v2 = vecs[:, 0], vecs[:, 1]
        show_grid = bool(params.get("show_grid", True))
        show_deriv = bool(params.get("show_derivation", False))

        grid_r = min(5, max(4, int(np.ceil(max(abs(l1), abs(l2), 2.5) + 1.0))))
        v_scale = 1.20
        p1 = v1 * v_scale
        p2 = v2 * v_scale

        plane = self.build_plane(band, x_range=(-grid_r, grid_r, 1), y_range=(-grid_r, grid_r, 1))
        origin = plane.c2p(0, 0)
        if show_grid:
            plane.prepare_for_nonlinear_transform()

        # Stationary plot-clipped coordinate axes (never distorted out of band)
        ptop = (band.plot_top if band.plot_top else band.plot_y + band.plot_h * 0.5) - 0.16
        x_ax = Arrow(np.array([band.left_x + 0.16, origin[1], 0.0]), np.array([band.right_x - 0.16, origin[1], 0.0]), buff=0, color=PALETTE["axis"], stroke_width=2.5, max_tip_length_to_length_ratio=0.04)
        y_ax = Arrow(np.array([origin[0], band.bottom_y + 0.16, 0.0]), np.array([origin[0], ptop, 0.0]), buff=0, color=PALETTE["axis"], stroke_width=2.5, max_tip_length_to_length_ratio=0.04)
        x_ax.set_z_index(-1)
        y_ax.set_z_index(-1)

        span_ext = grid_r * 1.4
        s1_a, s1_b = self.clip_line_to_plot(plane.c2p(*(-v1 * span_ext)), plane.c2p(*(v1 * span_ext)), band, pad=0.14)
        s2_a, s2_b = self.clip_line_to_plot(plane.c2p(*(-v2 * span_ext)), plane.c2p(*(v2 * span_ext)), band, pad=0.14)
        span1 = DashedLine(s1_a, s1_b, color=PALETTE["vec_a"], stroke_width=3.2, stroke_opacity=0.78, dash_length=0.16)
        span2 = DashedLine(s2_a, s2_b, color=PALETTE["vec_b"], stroke_width=3.2, stroke_opacity=0.78, dash_length=0.16)

        i_end = self.clip_point_in_plot(plane.c2p(1, 0), origin, band)
        j_end = self.clip_point_in_plot(plane.c2p(0, 1), origin, band)
        ti_end = self.clip_point_in_plot(plane.c2p(float(mat[0, 0]), float(mat[1, 0])), origin, band)
        tj_end = self.clip_point_in_plot(plane.c2p(float(mat[0, 1]), float(mat[1, 1])), origin, band)
        i_vec = Arrow(origin, i_end, buff=0, color=PALETTE["coral"], stroke_width=4.0, stroke_opacity=0.58, max_tip_length_to_length_ratio=0.22)
        j_vec = Arrow(origin, j_end, buff=0, color=PALETTE["coral"], stroke_width=4.0, stroke_opacity=0.58, max_tip_length_to_length_ratio=0.22)
        ti_vec = Arrow(origin, ti_end, buff=0, color=PALETTE["coral"], stroke_width=4.0, stroke_opacity=0.45, max_tip_length_to_length_ratio=0.18)
        tj_vec = Arrow(origin, tj_end, buff=0, color=PALETTE["coral"], stroke_width=4.0, stroke_opacity=0.45, max_tip_length_to_length_ratio=0.18)

        ep1 = self.clip_point_in_plot(plane.c2p(float(p1[0]), float(p1[1])), origin, band)
        ep2 = self.clip_point_in_plot(plane.c2p(float(p2[0]), float(p2[1])), origin, band)
        tp1 = self.clip_point_in_plot(plane.c2p(float((mat @ p1)[0]), float((mat @ p1)[1])), origin, band)
        tp2 = self.clip_point_in_plot(plane.c2p(float((mat @ p2)[0]), float((mat @ p2)[1])), origin, band)
        ev1 = Arrow(origin, ep1, buff=0, color=PALETTE["vec_a"], stroke_width=8.5, max_tip_length_to_length_ratio=0.20)
        ev2 = Arrow(origin, ep2, buff=0, color=PALETTE["vec_b"], stroke_width=8.5, max_tip_length_to_length_ratio=0.20)
        tev1 = Arrow(origin, tp1, buff=0, color=PALETTE["vec_a"], stroke_width=9.5, max_tip_length_to_length_ratio=0.15)
        tev2 = Arrow(origin, tp2, buff=0, color=PALETTE["vec_b"], stroke_width=9.5, max_tip_length_to_length_ratio=0.15)

        # ONE large unified header card across the top band (>= 48 px glyphs, >= 45 px horizontal gap between columns)
        top_card = self.add_top_card(band)
        card_left = top_card.get_left()[0] + 0.34
        card_right = top_card.get_right()[0] - 0.34
        card_cy = top_card.get_center()[1]
        col_gap = 0.46  # ~55 px gap at 1080 width (> 40 px requirement)

        mat_tex = self.make_tex(format_matrix_latex(params["matrix"], "A"), color=PALETTE["ink"], target_h=1.22, max_w=band.width * 0.36)
        mat_tex.move_to(np.array([card_left + mat_tex.width * 0.5, card_cy, 0.0]))
        right_col_w = max(2.2, card_right - (mat_tex.get_right()[0] + col_gap))

        eq_tex = self.make_tex(DERIVATION_STEPS[0], color=PALETTE["accent"], target_h=0.62, max_w=right_col_w)
        eq_tex.move_to(np.array([card_right - eq_tex.width * 0.5, card_cy + 0.44, 0.0]))

        if show_grid:
            self.add(plane)
        self.add(x_ax, y_ax, span1, span2)
        self.add_clip_masks(band)
        self.add(top_card, mat_tex, eq_tex)
        if self._is_hook:
            self.add(i_vec, j_vec, ev1, ev2)
            self.wait_for_beat("show_eigen", default_at=0.1)
            self.wait_for_beat("transform_start", default_at=0.25)
        else:
            self.play_timed(Create(i_vec), Create(j_vec), Create(ev1), Create(ev2), run_time=0.75)
            self.wait_for_beat("show_eigen", default_at=1.2)
            self.wait_for_beat("transform_start", default_at=1.6)
        tr = [
            ev1.animate.become(tev1),
            ev2.animate.become(tev2),
            i_vec.animate.become(ti_vec),
            j_vec.animate.become(tj_vec),
        ]
        if show_grid:
            tr.insert(0, ApplyMatrix(mat, plane, about_point=origin))
        self.play_timed(*tr, run_time=1.6)

        self.wait_for_beat("show_values", default_at=3.4)
        from manim import Group
        lam1_tex = self.make_tex(rf"\lambda_1 = {fmt_num(l1)}", color=PALETTE["vec_a"], target_h=0.54)
        lam2_tex = self.make_tex(rf"\lambda_2 = {fmt_num(l2)}", color=PALETTE["vec_b"], target_h=0.54)
        lams_grp = Group(lam1_tex, lam2_tex).arrange(RIGHT, buff=0.34)
        if lams_grp.width > right_col_w:
            lams_grp.scale(right_col_w / lams_grp.width)
        lams_grp.move_to(np.array([card_right - lams_grp.width * 0.5, card_cy - 0.50, 0.0]))
        lams_grp.set_z_index(10)
        self.play_timed(FadeIn(lams_grp), run_time=0.65)

        if show_deriv:
            self.wait_for_beat("show_derivation", default_at=4.6)
            cur_eq = eq_tex
            for step_str in DERIVATION_STEPS[1:]:
                nxt_eq = self.make_tex(step_str, color=PALETTE["accent"], target_h=0.62, max_w=right_col_w)
                nxt_eq.move_to(np.array([card_right - nxt_eq.width * 0.5, card_cy + 0.44, 0.0]))
                self.play_timed(FadeOut(cur_eq), run_time=0.22)
                self.play_timed(FadeIn(nxt_eq), run_time=0.38)
                cur_eq = nxt_eq
                self.wait_timed(0.45)

        self.wait_for_beat("end", default_at=self._total_dur)
        self.finish_hold()
