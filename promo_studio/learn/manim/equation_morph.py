"""Manim math2d template: equation_morph — derivation animated over the warped 2D grid with eigenvectors visible."""
from __future__ import annotations

import numpy as np
from manim import (
    Arrow,
    DashedLine,
    DOWN,
    FadeIn,
    FadeOut,
)

from promo_studio.learn import registry as learn_registry
from promo_studio.learn.manim._base import (
    PALETTE,
    LearnMathScene,
)


def compute_summary(params: dict) -> dict:
    steps = list(params["steps"])
    checks = learn_registry.check_equation_steps_sympy(steps)
    return {"steps_count": len(steps), "sympy_checks": checks}


def required_katex(params: dict) -> list[tuple[str, str, bool]]:
    return [(st, PALETTE["ink"], True) for st in params["steps"]]


class EquationMorphScene(LearnMathScene):
    def construct(self) -> None:
        params, band = self.setup_scene()
        steps = list(params["steps"])
        title = str(params.get("title") or "").strip()
        mat = np.array(params.get("matrix") or [[2.0, 1.0], [1.0, 2.0]], dtype=float)

        # Build warped coordinate grid + visible eigenvectors so derivations NEVER float alone on an empty frame.
        plane = self.build_plane(band, x_range=(-4, 4, 1), y_range=(-4, 4, 1))
        origin = plane.c2p(0, 0)
        plane.prepare_for_nonlinear_transform()
        plane.apply_matrix(mat, about_point=origin)

        vals, vecs = np.linalg.eig(mat)
        self.add(plane)
        if np.max(np.abs(vals.imag)) <= 1e-5:
            rvals = np.real(vals)
            rvecs = np.real(vecs)
            order = np.argsort(-np.abs(rvals))
            v1, v2 = rvecs[:, order[0]], rvecs[:, order[1]]
            span_ext = 3.7
            for vec, col in ((v1, PALETTE["vec_a"]), (v2, PALETTE["vec_b"])):
                sp = DashedLine(
                    plane.c2p(*(-vec * span_ext)),
                    plane.c2p(*(vec * span_ext)),
                    color=col,
                    stroke_width=3.0,
                    stroke_opacity=0.75,
                    dash_length=0.16,
                )
                tip = np.clip(mat @ (vec * 1.15), -3.6, 3.6)
                arr = Arrow(origin, plane.c2p(float(tip[0]), float(tip[1])), buff=0, color=col, stroke_width=8.5, max_tip_length_to_length_ratio=0.16)
                self.add(sp, arr)

        card_y = band.header_y + 0.05
        if title:
            lbl = self.make_label(title, color=PALETTE["teal"], font_size=40, max_w=band.width * 0.88)
            lbl.move_to(np.array([band.center_x, band.top_y - 0.36, 0.0]))
            self.clamp_in_band(lbl, band)
            lbl_bg = self.add_badge(lbl, pad=0.10)
            self.add(lbl_bg, lbl)
            card_y = lbl_bg.get_bottom()[1] - 0.72

        cur_mob = self.make_tex(steps[0], color=PALETTE["ink"], target_h=0.96, max_w=band.width * 0.90)
        cur_mob.move_to(np.array([band.center_x, card_y, 0.0]))
        self.clamp_in_band(cur_mob, band)
        cur_bg = self.add_badge(cur_mob, pad=0.18)
        # Frame 0 has BOTH the warped grid + eigenvectors AND step 1 visible immediately (zero dead frames!)
        self.add(cur_bg, cur_mob)

        self.wait_for_beat("step_1", default_at=0.45)
        n = len(steps)
        avail = max(1.4, self._total_dur - 1.2)
        per_step = avail / max(1, n - 1)
        for idx in range(1, n):
            beat_name = f"step_{idx + 1}"
            self.wait_for_beat(beat_name, default_at=self._t + per_step * 0.45)
            nxt_mob = self.make_tex(steps[idx], color=PALETTE["ink"], target_h=0.96, max_w=band.width * 0.90)
            nxt_mob.move_to(cur_mob.get_center())
            self.clamp_in_band(nxt_mob, band)
            nxt_bg = self.add_badge(nxt_mob, pad=0.18)
            self.play_timed(FadeOut(cur_bg), FadeOut(cur_mob), FadeIn(nxt_bg, shift=DOWN * 0.08), FadeIn(nxt_mob, shift=DOWN * 0.08), run_time=0.65)
            cur_mob, cur_bg = nxt_mob, nxt_bg

        self.finish_hold()
