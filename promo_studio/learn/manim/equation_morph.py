"""Manim math2d template: equation_morph."""
from __future__ import annotations

import numpy as np
from manim import (
    DOWN,
    FadeIn,
    Line,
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

        y_mid = band.center_y + 0.15
        if title:
            lbl = self.make_label(title, color=PALETTE["teal"], font_size=34, max_w=band.width * 0.90)
            lbl.move_to(np.array([band.center_x, band.header_y + 0.25, 0.0]))
            underline = Line(
                np.array([band.left_x + 0.6, band.header_y - 0.15, 0.0]),
                np.array([band.right_x - 0.6, band.header_y - 0.15, 0.0]),
                color=PALETTE["grid_major"],
                stroke_width=2.0,
            )
            self.play_timed(FadeIn(lbl), FadeIn(underline), run_time=0.5)

        cur_mob = self.make_tex(steps[0], color=PALETTE["ink"], target_h=1.22, max_w=band.width * 0.90)
        cur_mob.move_to(np.array([band.center_x, y_mid, 0.0]))
        self.wait_for_beat("step_1", default_at=0.45)
        self.play_timed(FadeIn(cur_mob, shift=DOWN * 0.15), run_time=0.75)

        n = len(steps)
        avail = max(1.5, self._total_dur - 1.8)
        per_step = avail / max(1, n - 1)
        for idx in range(1, n):
            beat_name = f"step_{idx + 1}"
            self.wait_for_beat(beat_name, default_at=self._t + per_step * 0.45)
            nxt_mob = self.make_tex(steps[idx], color=PALETTE["ink"], target_h=1.22, max_w=band.width * 0.90)
            nxt_mob.move_to(np.array([band.center_x, y_mid, 0.0]))
            self.fade_swap(cur_mob, nxt_mob, run_time=0.8)
            cur_mob = nxt_mob

        self.finish_hold()
