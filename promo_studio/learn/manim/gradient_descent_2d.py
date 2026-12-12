"""Manim math2d template: gradient_descent_2d (safe expression parser)."""
from __future__ import annotations

import numpy as np
from manim import (
    Arrow,
    Create,
    Dot,
    DOWN,
    FadeIn,
    FadeOut,
    Line,
    VGroup,
)

from promo_studio.learn import registry as learn_registry
from promo_studio.learn.manim._base import (
    PALETTE,
    LearnMathScene,
)


def compute_descent(params: dict) -> dict:
    expr = str(params["expr"])
    x = float(params["x0"])
    y = float(params["y0"])
    lr = float(params["lr"])
    steps = int(params["steps"])

    path = []
    for k in range(steps + 1):
        val = learn_registry.eval_math_func(expr, x=x, y=y)
        gx, gy = learn_registry.eval_math_grad(expr, x=x, y=y)
        path.append({"step": k, "x": float(x), "y": float(y), "f": float(val), "gx": float(gx), "gy": float(gy)})
        if k < steps:
            x = float(np.clip(x - lr * gx, -1e4, 1e4))
            y = float(np.clip(y - lr * gy, -1e4, 1e4))
    return {"path": path, "lr": lr, "expr": expr}


def compute_summary(params: dict) -> dict:
    res = compute_descent(params)
    last = res["path"][-1]
    return {
        "steps": len(res["path"]) - 1,
        "start": [round(res["path"][0]["x"], 4), round(res["path"][0]["y"], 4)],
        "end": [round(last["x"], 4), round(last["y"], 4)],
        "f_end": round(last["f"], 6),
    }


def _step_latex(p: dict, lr: float) -> str:
    return rf"\text{{step }} {p['step']}:\; ({p['x']:.2f},\,{p['y']:.2f}),\; f = {p['f']:.2f},\; \eta = {lr:.2f}"


def required_katex(params: dict) -> list[tuple[str, str, bool]]:
    res = compute_descent(params)
    lr = res["lr"]
    expr_tex = str(params["expr"]).replace("**", "^").replace("*", r"\cdot ")
    items = [
        (rf"f(x, y) = {expr_tex}", PALETTE["ink"], True),
    ]
    for p in res["path"]:
        items.append((_step_latex(p, lr), PALETTE["accent"], False))
    return items


def _marching_contours(plane, expr: str, grid_r: float = 3.8, n: int = 56) -> VGroup:
    xs = np.linspace(-grid_r, grid_r, n)
    ys = np.linspace(-grid_r, grid_r, n)
    Z = np.zeros((n, n), dtype=float)
    for j, yv in enumerate(ys):
        for i, xv in enumerate(xs):
            try:
                Z[j, i] = learn_registry.eval_math_func(expr, x=float(xv), y=float(yv))
            except Exception:
                Z[j, i] = np.nan

    finite = Z[np.isfinite(Z)]
    zmin, zmax = float(np.percentile(finite, 5)), float(np.percentile(finite, 92))
    if zmax <= zmin:
        zmax = zmin + 1.0
    levels = np.linspace(zmin + 0.06 * (zmax - zmin), zmax, 9)
    colors = ["#2A6F97", "#3BC9DB", "#4CA6A8", "#78B87E", "#A9C868", "#D2CB56", "#F2C94C", "#E89B40", "#FF6B6B"]
    group = VGroup()

    def _interp(p1, p2, v1, v2, lvl):
        if abs(v2 - v1) < 1e-12:
            t = 0.5
        else:
            t = (lvl - v1) / (v2 - v1)
        return p1[0] + t * (p2[0] - p1[0]), p1[1] + t * (p2[1] - p1[1])

    for li, lvl in enumerate(levels):
        col = colors[li % len(colors)]
        segs = VGroup()
        for j in range(n - 1):
            for i in range(n - 1):
                v00, v10, v11, v01 = Z[j, i], Z[j, i + 1], Z[j + 1, i + 1], Z[j + 1, i]
                if not all(np.isfinite([v00, v10, v11, v01])):
                    continue
                idx = (1 if v00 >= lvl else 0) | (2 if v10 >= lvl else 0) | (4 if v11 >= lvl else 0) | (8 if v01 >= lvl else 0)
                if idx == 0 or idx == 15:
                    continue
                p00, p10 = (xs[i], ys[j]), (xs[i + 1], ys[j])
                p11, p01 = (xs[i + 1], ys[j + 1]), (xs[i], ys[j + 1])
                edges = []
                if (idx & 1) != (idx & 2) >> 1:
                    edges.append(_interp(p00, p10, v00, v10, lvl))
                if (idx & 2) >> 1 != (idx & 4) >> 2:
                    edges.append(_interp(p10, p11, v10, v11, lvl))
                if (idx & 4) >> 2 != (idx & 8) >> 3:
                    edges.append(_interp(p11, p01, v11, v01, lvl))
                if (idx & 8) >> 3 != (idx & 1):
                    edges.append(_interp(p01, p00, v01, v00, lvl))
                if len(edges) >= 2:
                    segs.add(Line(plane.c2p(*edges[0]), plane.c2p(*edges[1]), color=col, stroke_width=2.0, stroke_opacity=0.68))
        if len(segs) > 0:
            group.add(segs)
    return group


class GradientDescent2dScene(LearnMathScene):
    def construct(self) -> None:
        params, band = self.setup_scene()
        res = compute_descent(params)
        path = res["path"]
        lr = res["lr"]
        expr = res["expr"]

        plane = self.build_plane(band, x_range=(-4, 4, 1), y_range=(-4, 4, 1))
        contours = _marching_contours(plane, expr, grid_r=3.8, n=52)

        expr_tex = expr.replace("**", "^").replace("*", r"\cdot ")
        fn_tex = self.make_tex(
            rf"f(x, y) = {expr_tex}",
            color=PALETTE["ink"],
            target_h=0.76,
            max_w=band.width * 0.92,
        )
        fn_tex.move_to(np.array([band.center_x, band.top_y - 0.56, 0.0]))
        self.clamp_in_band(fn_tex, band)
        fn_bg = self.add_badge(fn_tex, pad=0.14)

        step_tex = self.make_tex(_step_latex(path[0], lr), color=PALETTE["accent"], target_h=0.62, max_w=band.width * 0.92, display=False)
        step_tex.next_to(fn_bg, DOWN, buff=0.18)
        self.clamp_in_band(step_tex, band)
        st_bg = self.add_badge(step_tex, pad=0.10)

        ball = Dot(plane.c2p(path[0]["x"], path[0]["y"]), radius=0.13, color=PALETTE["coral"])

        trail = VGroup()
        pre_k = 2 if (self._is_hook and len(path) >= 4) else 0
        if pre_k > 0:
            for k in range(pre_k):
                p0, p1 = path[k], path[k + 1]
                c0 = plane.c2p(float(np.clip(p0["x"], -3.85, 3.85)), float(np.clip(p0["y"], -3.85, 3.85)))
                c1 = plane.c2p(float(np.clip(p1["x"], -3.85, 3.85)), float(np.clip(p1["y"], -3.85, 3.85)))
                trail.add(Line(c0, c1, color=PALETTE["i_hat"], stroke_width=4.6))
            plast = path[pre_k]
            ball.move_to(plane.c2p(float(np.clip(plast["x"], -3.85, 3.85)), float(np.clip(plast["y"], -3.85, 3.85))))
            self.add(trail)

        # Frame 0 is NEVER blank (and mid-action if is_hook): grid, contours, header formula, and ball are immediately visible!
        self.add(plane, contours, fn_bg, fn_tex, st_bg, step_tex, ball)
        if not self._is_hook:
            self.wait_for_beat("show_contours", default_at=0.35)
            self.wait_for_beat("start_descent", default_at=1.1)
        else:
            self.wait_for_beat("start_descent", default_at=0.15)
        n_steps = len(path) - 1
        step_dt = min(0.55, max(0.28, (self._total_dur - 1.4) / max(1, n_steps - pre_k)))
        cur_step_mob, cur_st_bg = step_tex, st_bg
        for k in range(pre_k, n_steps):
            p0, p1 = path[k], path[k + 1]
            c0 = plane.c2p(float(np.clip(p0["x"], -3.85, 3.85)), float(np.clip(p0["y"], -3.85, 3.85)))
            c1 = plane.c2p(float(np.clip(p1["x"], -3.85, 3.85)), float(np.clip(p1["y"], -3.85, 3.85)))
            seg = Line(c0, c1, color=PALETTE["i_hat"], stroke_width=4.6)
            next_tex = self.make_tex(_step_latex(p1, lr), color=PALETTE["accent"], target_h=0.62, max_w=band.width * 0.92, display=False)
            next_tex.move_to(cur_step_mob.get_center())
            self.clamp_in_band(next_tex, band)
            next_bg = self.add_badge(next_tex, pad=0.10)
            self.remove(cur_step_mob, cur_st_bg)
            self.add(next_bg, next_tex)
            self.play_timed(
                Create(seg),
                ball.animate.move_to(c1),
                run_time=step_dt,
            )
            trail.add(seg)
            cur_step_mob, cur_st_bg = next_tex, next_bg

        self.wait_for_beat("converge", default_at=self._t)
        self.wait_for_beat("end", default_at=self._total_dur)
        self.finish_hold()
