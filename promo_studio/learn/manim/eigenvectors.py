"""Manim math2d template: eigenvectors (with optional characteristic equation derivation over the warped grid)."""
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
    LEFT,
    RIGHT,
    UP,
    VGroup,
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
        v_scale = 1.25
        p1 = v1 * v_scale
        p2 = v2 * v_scale

        plane = self.build_plane(band, x_range=(-grid_r, grid_r, 1), y_range=(-grid_r, grid_r, 1))
        origin = plane.c2p(0, 0)
        if show_grid:
            plane.prepare_for_nonlinear_transform()

        span_ext = grid_r * 0.94
        span1 = DashedLine(
            plane.c2p(*(-v1 * span_ext)),
            plane.c2p(*(v1 * span_ext)),
            color=PALETTE["vec_a"],
            stroke_width=3.2,
            stroke_opacity=0.78,
            dash_length=0.16,
        )
        span2 = DashedLine(
            plane.c2p(*(-v2 * span_ext)),
            plane.c2p(*(v2 * span_ext)),
            color=PALETTE["vec_b"],
            stroke_width=3.2,
            stroke_opacity=0.78,
            dash_length=0.16,
        )

        i_vec = Arrow(origin, plane.c2p(1, 0), buff=0, color=PALETTE["coral"], stroke_width=4.0, stroke_opacity=0.58, max_tip_length_to_length_ratio=0.22)
        j_vec = Arrow(origin, plane.c2p(0, 1), buff=0, color=PALETTE["coral"], stroke_width=4.0, stroke_opacity=0.58, max_tip_length_to_length_ratio=0.22)
        ti_vec = Arrow(origin, plane.c2p(float(mat[0, 0]), float(mat[1, 0])), buff=0, color=PALETTE["coral"], stroke_width=4.0, stroke_opacity=0.45, max_tip_length_to_length_ratio=0.18)
        tj_vec = Arrow(origin, plane.c2p(float(mat[0, 1]), float(mat[1, 1])), buff=0, color=PALETTE["coral"], stroke_width=4.0, stroke_opacity=0.45, max_tip_length_to_length_ratio=0.18)

        ev1 = Arrow(origin, plane.c2p(float(p1[0]), float(p1[1])), buff=0, color=PALETTE["vec_a"], stroke_width=8.5, max_tip_length_to_length_ratio=0.20)
        ev2 = Arrow(origin, plane.c2p(float(p2[0]), float(p2[1])), buff=0, color=PALETTE["vec_b"], stroke_width=8.5, max_tip_length_to_length_ratio=0.20)
        tp1 = np.clip(mat @ p1, -grid_r * 0.92, grid_r * 0.92)
        tp2 = np.clip(mat @ p2, -grid_r * 0.92, grid_r * 0.92)
        tev1 = Arrow(origin, plane.c2p(float(tp1[0]), float(tp1[1])), buff=0, color=PALETTE["vec_a"], stroke_width=9.5, max_tip_length_to_length_ratio=0.15)
        tev2 = Arrow(origin, plane.c2p(float(tp2[0]), float(tp2[1])), buff=0, color=PALETTE["vec_b"], stroke_width=9.5, max_tip_length_to_length_ratio=0.15)

        mat_tex = self.make_tex(format_matrix_latex(params["matrix"], "A"), color=PALETTE["ink"], target_h=1.42, max_w=band.width * 0.48)
        mat_tex.move_to(np.array([band.left_x + mat_tex.width * 0.5 + 0.22, band.header_y + 0.22, 0.0]))
        self.clamp_in_band(mat_tex, band)
        mat_bg = self.add_badge(mat_tex, pad=0.16)

        eq_tex = self.make_tex(DERIVATION_STEPS[0], color=PALETTE["accent"], target_h=0.86, max_w=band.width * 0.46)
        eq_tex.move_to(np.array([band.right_x - eq_tex.width * 0.5 - 0.22, band.header_y + 0.56, 0.0]))
        self.clamp_in_band(eq_tex, band)
        eq_bg = self.add_badge(eq_tex, pad=0.14)

        # Frame 0 is NEVER blank: grid, span lines, and header badges are visible immediately.
        if show_grid:
            self.add(plane)
        self.add(span1, span2, mat_bg, mat_tex, eq_bg, eq_tex)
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
        lam1_tex = self.make_tex(rf"\lambda_1 = {fmt_num(l1)}", color=PALETTE["vec_a"], target_h=0.78, max_w=band.width * 0.44)
        lam2_tex = self.make_tex(rf"\lambda_2 = {fmt_num(l2)}", color=PALETTE["vec_b"], target_h=0.78, max_w=band.width * 0.44)
        lam1_tex.next_to(eq_bg, DOWN, buff=0.18).align_to(eq_bg, RIGHT)
        self.clamp_in_band(lam1_tex, band)
        l_bg1 = self.add_badge(lam1_tex, pad=0.12)
        lam2_tex.next_to(l_bg1, LEFT, buff=0.18).align_to(lam1_tex, UP)
        if lam2_tex.get_left()[0] < mat_bg.get_right()[0] + 0.14:
            lam2_tex.next_to(l_bg1, DOWN, buff=0.14).align_to(l_bg1, RIGHT)
        self.clamp_in_band(lam2_tex, band)
        l_bg2 = self.add_badge(lam2_tex, pad=0.12)
        self.play_timed(FadeIn(l_bg1), FadeIn(lam1_tex), FadeIn(l_bg2), FadeIn(lam2_tex), run_time=0.65)

        if show_deriv:
            self.wait_for_beat("show_derivation", default_at=4.6)
            cur_eq, cur_bg = eq_tex, eq_bg
            for step_str in DERIVATION_STEPS[1:]:
                nxt_eq = self.make_tex(step_str, color=PALETTE["accent"], target_h=0.86, max_w=band.width * 0.50)
                nxt_eq.move_to(cur_eq.get_center())
                self.clamp_in_band(nxt_eq, band)
                nxt_bg = self.add_badge(nxt_eq, pad=0.12)
                self.play_timed(FadeOut(cur_bg), FadeOut(cur_eq), FadeIn(nxt_bg), FadeIn(nxt_eq), run_time=0.65)
                cur_eq, cur_bg = nxt_eq, nxt_bg
                self.wait_timed(0.45)

        self.wait_for_beat("end", default_at=self._total_dur)
        self.finish_hold()
