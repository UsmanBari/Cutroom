"""Manim math2d template: eigenvectors."""
from __future__ import annotations

import numpy as np
from manim import (
    ApplyMatrix,
    Arrow,
    Create,
    DashedLine,
    DOWN,
    FadeIn,
    LEFT,
    NumberPlane,
    RIGHT,
    UP,
)

from promo_studio.learn.manim._base import (
    PALETTE,
    LearnMathScene,
    fmt_num,
    format_matrix_latex,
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
    return [
        (format_matrix_latex(params["matrix"], "A"), PALETTE["ink"], True),
        (rf"\lambda_1 = {fmt_num(l1)}", PALETTE["vec_a"], True),
        (rf"\lambda_2 = {fmt_num(l2)}", PALETTE["vec_b"], True),
        (r"A\vec{v} = \lambda\vec{v}", PALETTE["accent"], True),
    ]


class EigenvectorsScene(LearnMathScene):
    def construct(self) -> None:
        params, band = self.setup_scene()
        mat = np.array(params["matrix"], dtype=float)
        vals, vecs = compute_eigen(params["matrix"])
        l1, l2 = float(vals[0]), float(vals[1])
        v1, v2 = vecs[:, 0], vecs[:, 1]
        show_grid = bool(params.get("show_grid", True))

        # Scale eigenvectors cleanly inside [-3.2, 3.2] even after multiplication
        grid_r = max(4, int(np.ceil(max(abs(l1), abs(l2), 2.5) + 1.2)))
        grid_r = min(grid_r, 6)
        v_scale = 1.15
        p1 = v1 * v_scale
        p2 = v2 * v_scale

        plane = self.build_plane(band, x_range=(-grid_r, grid_r, 1), y_range=(-grid_r, grid_r, 1))
        origin = plane.c2p(0, 0)
        if show_grid:
            plane.prepare_for_nonlinear_transform()

        # Dashed infinite span lines for v1 and v2
        span_ext = grid_r * 0.92
        span1 = DashedLine(
            plane.c2p(*(-v1 * span_ext)),
            plane.c2p(*(v1 * span_ext)),
            color=PALETTE["vec_a"],
            stroke_width=2.2,
            stroke_opacity=0.65,
            dash_length=0.14,
        )
        span2 = DashedLine(
            plane.c2p(*(-v2 * span_ext)),
            plane.c2p(*(v2 * span_ext)),
            color=PALETTE["vec_b"],
            stroke_width=2.2,
            stroke_opacity=0.65,
            dash_length=0.14,
        )

        # Standard basis vectors (to contrast with eigenvectors!)
        i_vec = Arrow(origin, plane.c2p(1, 0), buff=0, color=PALETTE["i_hat"], stroke_width=3.5, stroke_opacity=0.72, max_tip_length_to_length_ratio=0.22)
        j_vec = Arrow(origin, plane.c2p(0, 1), buff=0, color=PALETTE["j_hat"], stroke_width=3.5, stroke_opacity=0.72, max_tip_length_to_length_ratio=0.22)
        ti_vec = Arrow(origin, plane.c2p(float(mat[0, 0]), float(mat[1, 0])), buff=0, color=PALETTE["i_hat"], stroke_width=3.5, stroke_opacity=0.55, max_tip_length_to_length_ratio=0.18)
        tj_vec = Arrow(origin, plane.c2p(float(mat[0, 1]), float(mat[1, 1])), buff=0, color=PALETTE["j_hat"], stroke_width=3.5, stroke_opacity=0.55, max_tip_length_to_length_ratio=0.18)

        # Eigenvectors v1, v2 -> l1*v1, l2*v2
        ev1 = Arrow(origin, plane.c2p(float(p1[0]), float(p1[1])), buff=0, color=PALETTE["vec_a"], stroke_width=6.5, max_tip_length_to_length_ratio=0.18)
        ev2 = Arrow(origin, plane.c2p(float(p2[0]), float(p2[1])), buff=0, color=PALETTE["vec_b"], stroke_width=6.5, max_tip_length_to_length_ratio=0.18)
        tp1 = np.clip(mat @ p1, -grid_r * 0.92, grid_r * 0.92)
        tp2 = np.clip(mat @ p2, -grid_r * 0.92, grid_r * 0.92)
        tev1 = Arrow(origin, plane.c2p(float(tp1[0]), float(tp1[1])), buff=0, color=PALETTE["vec_a"], stroke_width=7.0, max_tip_length_to_length_ratio=0.13)
        tev2 = Arrow(origin, plane.c2p(float(tp2[0]), float(tp2[1])), buff=0, color=PALETTE["vec_b"], stroke_width=7.0, max_tip_length_to_length_ratio=0.13)

        mat_tex = self.make_tex(format_matrix_latex(params["matrix"], "A"), color=PALETTE["ink"], target_h=min(1.05, band.header_h * 0.52), max_w=band.width * 0.50)
        mat_tex.move_to(np.array([band.left_x + mat_tex.width * 0.5 + 0.12, band.header_y + 0.25, 0.0]))
        mat_bg = self.add_badge(mat_tex, pad=0.13)

        eq_tex = self.make_tex(r"A\vec{v} = \lambda\vec{v}", color=PALETTE["accent"], target_h=0.54, max_w=band.width * 0.42)
        eq_tex.move_to(np.array([band.right_x - eq_tex.width * 0.5 - 0.12, band.header_y + 0.42, 0.0]))

        if show_grid:
            self.play_timed(Create(plane, lag_ratio=0.04), FadeIn(mat_bg), FadeIn(mat_tex), FadeIn(eq_tex), run_time=0.9)
        else:
            self.play_timed(FadeIn(mat_bg), FadeIn(mat_tex), FadeIn(eq_tex), run_time=0.6)

        self.play_timed(Create(span1), Create(span2), Create(i_vec), Create(j_vec), run_time=0.65)
        self.play_timed(Create(ev1), Create(ev2), run_time=0.65)

        # Beat 1: show_eigen (emphasize span invariance)
        self.wait_for_beat("show_eigen", default_at=2.3)

        # Beat 2: transform_start
        self.wait_for_beat("transform_start", default_at=2.6)
        tr = [
            ev1.animate.become(tev1),
            ev2.animate.become(tev2),
            i_vec.animate.become(ti_vec),
            j_vec.animate.become(tj_vec),
        ]
        if show_grid:
            tr.insert(0, ApplyMatrix(mat, plane, about_point=origin))
        self.play_timed(*tr, run_time=1.8)

        # Beat 3: show_values (numpy eigenvalues)
        self.wait_for_beat("show_values", default_at=4.6)
        lam1_tex = self.make_tex(rf"\lambda_1 = {fmt_num(l1)}", color=PALETTE["vec_a"], target_h=0.52, max_w=band.width * 0.40)
        lam2_tex = self.make_tex(rf"\lambda_2 = {fmt_num(l2)}", color=PALETTE["vec_b"], target_h=0.52, max_w=band.width * 0.40)
        lam1_tex.next_to(eq_tex, DOWN, buff=0.22).align_to(eq_tex, RIGHT)
        lam2_tex.next_to(lam1_tex, DOWN, buff=0.16).align_to(eq_tex, RIGHT)
        l_bg1 = self.add_badge(lam1_tex, pad=0.08)
        l_bg2 = self.add_badge(lam2_tex, pad=0.08)
        self.play_timed(FadeIn(l_bg1), FadeIn(lam1_tex), FadeIn(l_bg2), FadeIn(lam2_tex), run_time=0.7)

        self.wait_for_beat("end", default_at=self._total_dur)
        self.finish_hold()
