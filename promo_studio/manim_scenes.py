"""3Blue1Brown-style concept scenes with Manim Community.

- template "flow": built-in, parameterised pipeline animation (no LLM needed)
- template "custom": a coder agent writes Manim code from a brief, renders it,
  reads the error, fixes it (up to N tries), then a vision check looks at frames.
Output is an MP4 clip that the composer drops into the video.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

from . import llm
from .schema import Brand, ManimScene

FONT_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"
FPS = 30


def _header(w: int, h: int, brand: Brand, bg: str, box: dict | None = None) -> str:
    fw = 9.0 if h > w else (16.0 if w > h else 9.0)
    fh = fw * h / w
    c = brand.colors
    px = fw / w  # manim units per pixel
    box = box or dict(l=0.06 * w, r=0.94 * w, t=0.06 * h, b=0.94 * h)
    sl, sr = -fw / 2 + box["l"] * px, -fw / 2 + box["r"] * px
    st, sb = fh / 2 - box["t"] * px, fh / 2 - box["b"] * px
    return textwrap.dedent(f'''
    from manim import *
    import manimpango, glob
    for _f in glob.glob({str(FONT_DIR)!r} + "/*.ttf"):
        manimpango.register_font(_f)
    config.pixel_width = {w}
    config.pixel_height = {h}
    config.frame_width = {fw}
    config.frame_height = {fh:.4f}
    config.frame_rate = {FPS}
    config.background_color = "{bg}"
    FONT = "Outfit"
    INK = "{c.ink}"; BG = "{bg}"; PRIMARY = "{c.primary}"; ACCENT = "{c.accent}"; ACCENT2 = "{c.accent2}"
    CARD = "{c.card}"; MUTED = "{c.muted}"; TEXT = "#FFFFFF"
    FW, FH = {fw}, {fh:.4f}
    # safe box (platform UI never covers this), in scene units
    SAFE_L, SAFE_R, SAFE_T, SAFE_B = {sl:.3f}, {sr:.3f}, {st:.3f}, {sb:.3f}
    SAFE_W, SAFE_H = SAFE_R - SAFE_L, SAFE_T - SAFE_B
    SAFE_CX, SAFE_CY = (SAFE_L + SAFE_R) / 2, (SAFE_T + SAFE_B) / 2
    ''')


def flow_code(scene: ManimScene, duration: float, w: int, h: int, brand: Brand, box: dict | None = None,
              hold_from: float | None = None) -> str:
    steps = json.dumps(scene.steps)
    title = json.dumps(scene.title)
    portrait = h > w
    return _header(w, h, brand, brand.colors.ink, box) + textwrap.dedent(f'''
    STEPS = {steps}
    BUILD = {(hold_from or duration * 0.65):.3f}  # everything is on screen by this time, then it holds
    TITLE = {title}
    DUR = {duration:.3f}
    PORTRAIT = {portrait}

    class Flow(Scene):
        def construct(self):
            n = len(STEPS)
            # faint 3b1b-style grid
            grid = NumberPlane(x_range=[-FW, FW, 1], y_range=[-FH, FH, 1],
                               background_line_style={{"stroke_color": "#FFFFFF", "stroke_width": 1, "stroke_opacity": 0.06}},
                               axis_config={{"stroke_opacity": 0}})
            self.add(grid)
            title = Text(TITLE, font=FONT, weight=BOLD, color=TEXT).scale(0.95 if PORTRAIT else 0.8)
            if title.width > SAFE_W * 0.95:
                title.scale_to_fit_width(SAFE_W * 0.95)
            title.move_to([SAFE_CX, SAFE_T - title.height / 2 - 0.1, 0])

            colors = [PRIMARY, ACCENT2, ACCENT, PRIMARY, ACCENT2]
            nodes = VGroup()
            labels = [Text(s, font=FONT, weight=SEMIBOLD, color=TEXT).scale(0.8 if PORTRAIT else 0.6) for s in STEPS]
            bw_all = max(l.width for l in labels) + 1.0
            for i, s in enumerate(STEPS):
                label = labels[i]
                bw = max(bw_all, 4.8 if PORTRAIT else 2.6)
                box = RoundedRectangle(corner_radius=0.32, width=bw, height=label.height + 0.62,
                                       stroke_color=colors[i % 5], stroke_width=5,
                                       fill_color=colors[i % 5], fill_opacity=0.16)
                num = Text(str(i + 1), font=FONT, weight=BOLD, color=INK).scale(0.36)
                dot = Circle(radius=0.26, fill_color=colors[i % 5], fill_opacity=1, stroke_width=0)
                badge = VGroup(dot, num)
                label.move_to(box)
                badge.move_to(box.get_corner(UL)).shift(RIGHT * 0.05 + DOWN * 0.05)
                nodes.add(VGroup(box, label, badge))
            if PORTRAIT:
                nodes.arrange(DOWN, buff=0.62)
                nodes.set_y(-0.35)
            else:
                nodes.arrange(RIGHT, buff=0.75)
                if nodes.width > FW * 0.9:
                    nodes.scale_to_fit_width(FW * 0.9)
                nodes.set_y(-0.4)
            room_h = (title.get_bottom()[1] - 0.45) - SAFE_B
            nodes.scale_to_fit_width(SAFE_W * 0.96)
            if nodes.height > room_h:
                nodes.scale_to_fit_height(room_h)
            nodes.move_to([SAFE_CX, (title.get_bottom()[1] - 0.45 + SAFE_B) / 2, 0])

            arrows = VGroup()
            for a, b in zip(nodes[:-1], nodes[1:]):
                if PORTRAIT:
                    ar = Arrow(a.get_bottom(), b.get_top(), buff=0.12, stroke_width=6, color="#FFFFFF",
                               max_tip_length_to_length_ratio=0.35)
                else:
                    ar = Arrow(a.get_right(), b.get_left(), buff=0.12, stroke_width=6, color="#FFFFFF",
                               max_tip_length_to_length_ratio=0.35)
                ar.set_opacity(0.7)
                arrows.add(ar)

            # timing budget: fit everything inside DUR
            intro = 0.6
            per = max(0.45, (BUILD - intro - 0.8) / max(1, n))
            self.play(Write(title), run_time=intro)
            for i, node in enumerate(nodes):
                box, label, badge = node
                anims = [GrowFromCenter(box), FadeIn(label, shift=UP * 0.15), FadeIn(badge, scale=0.4)]
                self.play(*anims, run_time=per * 0.55, rate_func=smooth)
                if i < n - 1:
                    ar = arrows[i]
                    pulse = Dot(radius=0.1, color=ACCENT).move_to(ar.get_start())
                    self.play(GrowArrow(ar), run_time=per * 0.25)
                    self.play(MoveAlongPath(pulse, Line(ar.get_start(), ar.get_end())), run_time=per * 0.2, rate_func=linear)
                    self.remove(pulse)
            # payoff: last node glows, everything breathes
            last = nodes[-1][0]
            glow = last.copy().set_stroke(ACCENT, width=14, opacity=0.5).set_fill(opacity=0)
            glow.set_z_index(-1)
            self.play(FadeIn(glow), nodes[-1][0].animate.set_fill(ACCENT, opacity=0.28), run_time=0.8)
            self.wait(max(0.1, DUR - self.renderer.time - 0.05))
    ''')


CODER_SYSTEM = """You write Manim Community Edition (v0.19+) Python code for 3Blue1Brown-style explainer clips
inside marketing videos. Rules:
- The header (imports, config, colours, FONT, FW/FH) is already provided. Do NOT import or set config again.
- Write exactly one class `Custom(Scene)`. Use Text(..., font=FONT) for all text. Avoid MathTex unless the brief needs maths.
- Background is dark (BG). Use TEXT for text, PRIMARY/ACCENT/ACCENT2 for shapes. Keep EVERY element inside the safe box
  SAFE_L..SAFE_R (x) and SAFE_B..SAFE_T (y), centred on SAFE_CX/SAFE_CY; phone app UI covers everything outside it.
  Big readable text (min scale 0.45) because it is watched on phones.
- Total run time must be close to DUR seconds; end with self.wait() to fill the rest.
- Smooth, purposeful motion: Create, Write, Transform, GrowFromCenter, LaggedStart. No random numbers.
Return only the Python code in one ```python block."""


def custom_code(scene: ManimScene, duration: float, w: int, h: int, brand: Brand, error: str = "", prev: str = "",
                box: dict | None = None, llm_config=None) -> str:
    user = f"BRIEF: {scene.brief}\nTITLE: {scene.title}\nDUR = {duration:.2f} seconds\nFrame: {'portrait' if h > w else 'landscape'}"
    if error:
        user += f"\n\nYour previous code failed:\n```python\n{prev}\n```\nError:\n{error[-2500:]}\nFix it."
    code = llm.extract_code(llm.complete(CODER_SYSTEM, user, max_tokens=6000, config=llm_config))
    return _header(w, h, brand, brand.colors.ink, box) + f"\nDUR = {duration:.3f}\n" + code


def _render(code: str, scene_cls: str, work: Path) -> tuple[Path | None, str]:
    work.mkdir(parents=True, exist_ok=True)
    src = work / "scene.py"
    src.write_text(code, encoding="utf-8")
    cmd = [sys.executable, "-m", "manim", "render", str(src), scene_cls, "--format", "mp4",
           "--media_dir", str(work / "media"), "-o", "clip", "--disable_caching", "-v", "WARNING"]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
    clips = list((work / "media").rglob("clip.mp4"))
    if p.returncode != 0 or not clips:
        return None, (p.stderr or p.stdout)[-4000:]
    return clips[0], ""


def render(scene: ManimScene, duration: float, w: int, h: int, brand: Brand, cache: Path,
           tries: int = 3, log=print, box: dict | None = None, hold_from: float | None = None, llm_config=None) -> Path:
    """Render a manim scene to an mp4 of ~duration seconds; cached by content."""
    cache.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha1(f"{scene.model_dump_json()}|{duration:.2f}|{w}x{h}|{brand.colors.model_dump_json()}|{box}|{hold_from}|v6".encode()).hexdigest()[:14]
    out = cache / f"manim_{key}.mp4"
    if out.exists():
        return out
    work = cache / f"manim_{key}"
    if scene.template == "flow":
        clip, err = _render(flow_code(scene, duration, w, h, brand, box, hold_from), "Flow", work)
        if not clip:
            raise RuntimeError(f"Manim flow render failed:\n{err}")
    else:
        code, err, clip = scene.code and (_header(w, h, brand, brand.colors.ink, box) + f"\nDUR = {duration:.3f}\n" + scene.code) or "", "", None
        for t in range(1, tries + 1):
            if not code:
                code = custom_code(scene, duration, w, h, brand, box=box, llm_config=llm_config)
            log(f"[manim] custom scene attempt {t}")
            clip, err = _render(code, "Custom", work)
            if clip:
                break
            code = custom_code(scene, duration, w, h, brand, error=err, prev=code, box=box, llm_config=llm_config)
        if not clip:
            raise RuntimeError(f"Manim custom scene failed after {tries} tries:\n{err}")
    shutil.copy(clip, out)
    return out
