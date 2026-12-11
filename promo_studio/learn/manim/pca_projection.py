"""Manim math2d template: pca_projection."""
from __future__ import annotations

import numpy as np
from manim import (
    Create,
    DashedLine,
    Dot,
    DOWN,
    FadeIn,
    FadeOut,
    LaggedStart,
    Line,
    VGroup,
)

from promo_studio.learn.manim._base import (
    PALETTE,
    LearnMathScene,
)


def compute_pca(params: dict) -> dict:
    raw = params.get("points")
    if raw:
        X = np.array(raw, dtype=float)
    else:
        seed = int(params.get("seed", 7))
        n = int(params.get("n_points", 32))
        rng = np.random.default_rng(seed)
        theta = 0.58 + (seed % 5) * 0.09
        rot = np.array([[np.cos(theta), -np.sin(theta)], [np.sin(theta), np.cos(theta)]])
        z = rng.normal(loc=0.0, scale=[1.65, 0.44], size=(n, 2))
        X = z @ rot.T
    X = X - X.mean(axis=0, keepdims=True)
    max_abs = float(np.max(np.abs(X))) or 1.0
    if max_abs > 3.2:
        X = X * (3.1 / max_abs)
    cov = np.cov(X.T)
    evals, evecs = np.linalg.eigh(cov)
    order = np.argsort(-evals)
    evals = np.maximum(evals[order], 0.0)
    evecs = evecs[:, order]
    pc1 = evecs[:, 0]
    pc2 = evecs[:, 1]
    if pc1[0] < 0:
        pc1 = -pc1
    total_var = float(np.sum(evals)) or 1.0
    evr1 = float(evals[0] / total_var)
    evr2 = float(evals[1] / total_var)
    proj_coords = X @ pc1
    proj_pts = np.outer(proj_coords, pc1)
    return {
        "X": X,
        "pc1": pc1,
        "pc2": pc2,
        "evr1": evr1,
        "evr2": evr2,
        "proj_pts": proj_pts,
    }


def compute_summary(params: dict) -> dict:
    res = compute_pca(params)
    return {
        "n_points": int(len(res["X"])),
        "pc1": [round(float(res["pc1"][0]), 5), round(float(res["pc1"][1]), 5)],
        "explained_variance_ratio": round(res["evr1"], 5),
        "explained_variance_pct": round(res["evr1"] * 100.0, 2),
    }


def required_katex(params: dict) -> list[tuple[str, str, bool]]:
    res = compute_pca(params)
    pct = res["evr1"] * 100.0
    return [
        (r"\text{PC}_1 = \arg\max_{\|w\|=1} \mathrm{Var}(X w)", PALETTE["ink"], True),
        (rf"\text{{Variance kept: }} {pct:.1f}\%", PALETTE["accent"], True),
    ]


class PcaProjectionScene(LearnMathScene):
    def construct(self) -> None:
        params, band = self.setup_scene()
        res = compute_pca(params)
        X = res["X"]
        pc1, pc2 = res["pc1"], res["pc2"]
        proj_pts = res["proj_pts"]
        pct = res["evr1"] * 100.0
        show_pc2 = bool(params.get("show_pc2", True))

        plane = self.build_plane(band, x_range=(-4, 4, 1), y_range=(-4, 4, 1))
        title_tex = self.make_tex(
            r"\text{PC}_1 = \arg\max_{\|w\|=1} \mathrm{Var}(X w)",
            color=PALETTE["ink"],
            target_h=min(0.75, band.header_h * 0.40),
            max_w=band.width * 0.92,
        )
        title_tex.move_to(np.array([band.center_x, band.header_y + 0.42, 0.0]))
        t_bg = self.add_badge(title_tex, pad=0.12)

        dots = VGroup(*[
            Dot(plane.c2p(float(x), float(y)), radius=0.068, color=PALETTE["j_hat"])
            for x, y in X
        ])

        span = 3.65
        pc1_line = Line(
            plane.c2p(float(-pc1[0] * span), float(-pc1[1] * span)),
            plane.c2p(float(pc1[0] * span), float(pc1[1] * span)),
            color=PALETTE["i_hat"],
            stroke_width=4.5,
        )
        pc2_line = DashedLine(
            plane.c2p(float(-pc2[0] * 2.4), float(-pc2[1] * 2.4)),
            plane.c2p(float(pc2[0] * 2.4), float(pc2[1] * 2.4)),
            color=PALETTE["muted"],
            stroke_width=2.0,
            stroke_opacity=0.55,
            dash_length=0.12,
        )

        drop_lines = VGroup(*[
            DashedLine(
                plane.c2p(float(X[k, 0]), float(X[k, 1])),
                plane.c2p(float(proj_pts[k, 0]), float(proj_pts[k, 1])),
                color=PALETTE["muted"],
                stroke_width=1.6,
                stroke_opacity=0.65,
                dash_length=0.08,
            )
            for k in range(len(X))
        ])

        self.play_timed(Create(plane, lag_ratio=0.03), FadeIn(t_bg), FadeIn(title_tex), run_time=0.85)
        self.wait_for_beat("show_points", default_at=0.95)
        self.play_timed(LaggedStart(*[FadeIn(d, scale=0.6) for d in dots], lag_ratio=0.03), run_time=0.9)

        self.wait_for_beat("show_axis", default_at=2.1)
        ax_anims = [Create(pc1_line)]
        if show_pc2:
            ax_anims.append(Create(pc2_line))
        self.play_timed(*ax_anims, run_time=0.85)

        self.wait_for_beat("project", default_at=3.2)
        self.play_timed(LaggedStart(*[Create(dl) for dl in drop_lines], lag_ratio=0.02), run_time=0.6)
        proj_anims = [
            dots[k].animate.move_to(plane.c2p(float(proj_pts[k, 0]), float(proj_pts[k, 1]))).set_color(PALETTE["i_hat"])
            for k in range(len(X))
        ]
        self.play_timed(*proj_anims, FadeOut(drop_lines, run_time=0.9), run_time=1.2)

        self.wait_for_beat("show_variance", default_at=5.1)
        var_tex = self.make_tex(
            rf"\text{{Variance kept: }} {pct:.1f}\%",
            color=PALETTE["accent"],
            target_h=min(0.68, band.header_h * 0.36),
            max_w=band.width * 0.72,
        )
        var_tex.next_to(title_tex, DOWN, buff=0.22)
        v_bg = self.add_badge(var_tex, pad=0.10)
        self.play_timed(FadeIn(v_bg), FadeIn(var_tex), run_time=0.65)

        self.wait_for_beat("end", default_at=self._total_dur)
        self.finish_hold()
