"""Manim math2d template: linear_transform (clipped to plot band, unified large top card)."""
from __future__ import annotations

import numpy as np
from manim import (
    ApplyMatrix,
    Arrow,
    Create,
    DOWN,
    FadeIn,
    LEFT,
    NumberPlane,
    Polygon,
    RIGHT,
    UP,
)

from promo_studio.learn.manim._base import (
    PALETTE,
    LearnMathScene,
    fmt_num,
    format_matrix_latex,
)


def compute_summary(params: dict) -> dict:
    mat = np.array(params["matrix"], dtype=float)
    return {"det": round(float(np.linalg.det(mat)), 6)}


def required_katex(params: dict) -> list[tuple[str, str, bool]]:
    mat = np.array(params["matrix"], dtype=float)
    det = float(np.linalg.det(mat))
    items = [
        (format_matrix_latex(params["matrix"], "A"), PALETTE["ink"], True),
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
        ref_plane.set_z_index(-6)

        plane = self.build_plane(band, x_range=(-r, r, 1), y_range=(-r, r, 1))
        origin = plane.c2p(0, 0)

        # Stationary plot-clipped coordinate axes (arrows NEVER shoot out of frame during ApplyMatrix)
        ptop = (band.plot_top if band.plot_top else band.plot_y + band.plot_h * 0.5) - 0.16
        x_ax = Arrow(np.array([band.left_x + 0.16, origin[1], 0.0]), np.array([band.right_x - 0.16, origin[1], 0.0]), buff=0, color=PALETTE["axis"], stroke_width=2.6, max_tip_length_to_length_ratio=0.04)
        y_ax = Arrow(np.array([origin[0], band.bottom_y + 0.16, 0.0]), np.array([origin[0], ptop, 0.0]), buff=0, color=PALETTE["axis"], stroke_width=2.6, max_tip_length_to_length_ratio=0.04)
        x_ax.set_z_index(-1)
        y_ax.set_z_index(-1)

        i_end = self.clip_point_in_plot(plane.c2p(1, 0), origin, band)
        j_end = self.clip_point_in_plot(plane.c2p(0, 1), origin, band)
        i_vec = Arrow(origin, i_end, buff=0, color=PALETTE["i_hat"], stroke_width=8.0, max_tip_length_to_length_ratio=0.22)
        j_vec = Arrow(origin, j_end, buff=0, color=PALETTE["j_hat"], stroke_width=8.0, max_tip_length_to_length_ratio=0.22)

        ti_pt = self.clip_point_in_plot(plane.c2p(float(mat[0, 0]), float(mat[1, 0])), origin, band)
        tj_pt = self.clip_point_in_plot(plane.c2p(float(mat[0, 1]), float(mat[1, 1])), origin, band)
        ti_vec = Arrow(origin, ti_pt, buff=0, color=PALETTE["i_hat"], stroke_width=8.5, max_tip_length_to_length_ratio=0.16)
        tj_vec = Arrow(origin, tj_pt, buff=0, color=PALETTE["j_hat"], stroke_width=8.5, max_tip_length_to_length_ratio=0.16)

        unit_sq = None
        if show_det:
            pts = [plane.c2p(0, 0), plane.c2p(1, 0), plane.c2p(1, 1), plane.c2p(0, 1)]
            unit_sq = Polygon(*pts, color=PALETTE["i_hat"], fill_color=PALETTE["i_hat"], fill_opacity=0.22, stroke_width=3.0)

        # ONE large unified card at the top (>= 48 px glyphs, >= 45 px horizontal gap between columns)
        top_card = self.add_top_card(band)
        card_left = top_card.get_left()[0] + 0.36
        card_right = top_card.get_right()[0] - 0.36
        col_gap = 0.45

        mat_tex = self.make_tex(format_matrix_latex(params["matrix"], "A"), color=PALETTE["ink"], target_h=1.22, max_w=band.width * 0.38)
        mat_tex.move_to(np.array([card_left + mat_tex.width * 0.5, top_card.get_center()[1], 0.0]))
        right_col_w = max(2.0, card_right - (mat_tex.get_right()[0] + col_gap))

        i_lbl = self.make_tex(r"\hat{i}", color=PALETTE["i_hat"], target_h=0.50, display=False)
        j_lbl = self.make_tex(r"\hat{j}", color=PALETTE["j_hat"], target_h=0.50, display=False)
        i_lbl.next_to(i_vec.get_end(), DOWN + RIGHT * 0.3, buff=0.12)
        j_lbl.next_to(j_vec.get_end(), UP * 0.4 + LEFT * 0.3, buff=0.12)

        self.add(ref_plane, plane, x_ax, y_ax)
        self.add_clip_masks(band)
        self.add(top_card, mat_tex)

        plane.prepare_for_nonlinear_transform()
        step_mat = mat
        if self._is_hook:
            # Frame 0 opens mid-warp so the hook immediately shows transformed motion
            mid_mat = 0.55 * np.eye(2) + 0.45 * mat
            if abs(float(np.linalg.det(mid_mat))) > 1e-4:
                plane.apply_matrix(mid_mat, about_point=origin)
                if unit_sq is not None:
                    unit_sq.apply_matrix(mid_mat, about_point=origin)
                mi_pt = self.clip_point_in_plot(plane.c2p(float(mid_mat[0, 0]), float(mid_mat[1, 0])), origin, band)
                mj_pt = self.clip_point_in_plot(plane.c2p(float(mid_mat[0, 1]), float(mid_mat[1, 1])), origin, band)
                i_vec.become(Arrow(origin, mi_pt, buff=0, color=PALETTE["i_hat"], stroke_width=8.5, max_tip_length_to_length_ratio=0.18))
                j_vec.become(Arrow(origin, mj_pt, buff=0, color=PALETTE["j_hat"], stroke_width=8.5, max_tip_length_to_length_ratio=0.18))
                i_lbl.next_to(mi_pt, RIGHT * 0.4 + DOWN * 0.2, buff=0.12)
                j_lbl.next_to(mj_pt, UP * 0.4 + LEFT * 0.2, buff=0.12)
                step_mat = mat @ np.linalg.inv(mid_mat)
            self.add(i_vec, j_vec, i_lbl, j_lbl)
            if unit_sq is not None:
                self.add(unit_sq)
            self.wait_for_beat("transform_start", default_at=0.1)
        else:
            anims = [Create(i_vec), Create(j_vec), FadeIn(i_lbl), FadeIn(j_lbl)]
            if unit_sq is not None:
                anims.append(FadeIn(unit_sq))
            self.play_timed(*anims, run_time=0.8)
            self.wait_for_beat("transform_start", default_at=1.4)

        tr_anims = [
            ApplyMatrix(step_mat, plane, about_point=origin),
            i_vec.animate.become(ti_vec),
            j_vec.animate.become(tj_vec),
            i_lbl.animate.next_to(ti_pt, RIGHT * 0.4 + DOWN * 0.2, buff=0.12),
            j_lbl.animate.next_to(tj_pt, UP * 0.4 + LEFT * 0.2, buff=0.12),
        ]
        if unit_sq is not None:
            tr_anims.append(ApplyMatrix(step_mat, unit_sq, about_point=origin))
        self.play_timed(*tr_anims, run_time=1.8)

        if show_det:
            self.wait_for_beat("show_det", default_at=3.5)
            det_tex = self.make_tex(
                rf"\det(A) = {fmt_num(det_val)}",
                color=PALETTE["accent"],
                target_h=0.70,
                max_w=right_col_w,
            )
            det_tex.move_to(np.array([card_right - det_tex.width * 0.5, top_card.get_center()[1], 0.0]))
            self.play_timed(FadeIn(det_tex), run_time=0.65)

        self.wait_for_beat("end", default_at=self._total_dur)
        self.finish_hold()
