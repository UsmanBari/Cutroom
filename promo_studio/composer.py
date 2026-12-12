"""Storyboard -> HyperFrames project (index.html + assets) -> MP4.

This is where timing, layout maths, captions, transitions and sound come together.
"""
from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup
from PIL import Image

from . import audio, learn, manim_scenes, styles, voice
from .learn import registry as learn_registry
from .learn.manim import runner as learn_manim_runner
from .schema import SIZES, Brand, Storyboard

ROOT = Path(__file__).resolve().parent.parent
TPL = Path(__file__).parent / "templates"
NODE_MODULES = ROOT / "node_modules"

MIN_DUR = {
    "hook": 2.4, "pain": 4.2, "stat": 3.6, "brand": 2.6, "manim": 5.0, "math2d": 6.0,
    "screen": 4.6, "features": 4.6, "chart": 4.8,
    "kinetic": 2.3, "ui": 5.2, "chaos": 4.2, "statement": 3.2,
    "sim3d": 6.0, "eqcard": 4.2, "split": 6.5,
    "cta": 4.2,
}
CAPTION_TYPES = {"screen", "manim", "math2d", "chart", "features", "pain", "stat", "sim3d", "split"}  # ui/chaos are content-dense: no caption pill over them
# Platform-safe areas. "social": every word stays clear of the TikTok / Reels / Shorts UI
# (1080x1920: x 120-888, y 288-1248, captions at the bottom of that band).
# "full": for LinkedIn, websites and ads where no app UI covers the frame.
SAFE = {
    "social": {"portrait": dict(l=120, r=192, t=288, b=672, cap=150),
               "landscape": dict(l=110, r=110, t=80, b=96, cap=130),
               "square": dict(l=90, r=90, t=90, b=120, cap=130)},
    "full": {"portrait": dict(l=72, r=72, t=170, b=260, cap=150),
             "landscape": dict(l=110, r=110, t=80, b=96, cap=130),
             "square": dict(l=80, r=80, t=80, b=110, cap=130)},
}
LEAD, GAP, OVERLAP, END_HOLD = 0.28, 0.42, 0.5, 1.3
CHAR_W = 0.56  # average glyph width of the display font, in em

ICONS = {
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    "bolt": '<path d="M13 2L4 14h7l-1 8 9-12h-7l1-8z"/>',
    "chart": '<path d="M4 19V5M4 19h16M8 15l4-4 3 3 5-6"/>',
    "users": '<circle cx="9" cy="8" r="3.2"/><path d="M3 19c.6-3.2 3-5 6-5s5.4 1.8 6 5M16 5.2a3 3 0 010 5.6M18 14c1.6.6 2.7 2.4 3 5"/>',
    "book": '<path d="M4 5.5A2.5 2.5 0 016.5 3H20v15H6.5A2.5 2.5 0 004 20.5v-15zM4 20.5A2.5 2.5 0 016.5 23H20"/>',
    "target": '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="4.5"/><circle cx="12" cy="12" r="1"/>',
    "clock": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    "shield": '<path d="M12 3l7.5 3v6c0 4.5-3.2 7.8-7.5 9-4.3-1.2-7.5-4.5-7.5-9V6L12 3z"/><path d="M8.5 12l2.5 2.5 4.5-5"/>',
    "spark": '<path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5L18 18M18 6l-2.5 2.5M8.5 15.5L6 18"/>',
    "chat": '<path d="M4 5h16v11H9l-5 4V5z"/>',
    "school": '<path d="M3 9l9-5 9 5-9 5-9-5z"/><path d="M7 11.5V16c1.5 1.5 3 2 5 2s3.5-.5 5-2v-4.5"/>',
    "parent": '<circle cx="8" cy="6.5" r="2.6"/><circle cx="17" cy="9" r="2"/><path d="M3.5 20c.4-4 2.2-6.5 4.5-6.5s4.1 2.5 4.5 6.5M13.5 20c.3-3 1.6-5 3.5-5s3.2 2 3.5 5"/>',
}


def _svg(inner: str) -> str:
    return f'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round">{inner}</svg>'


def fit_font(
    lines: list[str],
    max_fs: float,
    width: float,
    max_h: float,
    lh: float = 1.06,
    min_fs: float = 40,
    single_line: bool = False,
) -> int:
    """Largest font size where text fits within width and max_h."""
    fs = max_fs
    words = [w for l in lines for w in l.split()] or [""]
    while fs > min_fs:
        if single_line:
            longest = max((len(l) for l in lines), default=0)
            if longest * CHAR_W * fs <= width * 0.92 and len(lines) * fs * lh <= max_h:
                return int(fs)
        elif max(len(w) for w in words) * CHAR_W * fs <= width * 0.98:
            rows = 0
            for l in lines:
                # greedy wrap
                cur = 0.0
                r = 1
                for w in l.split():
                    ww = (len(w) + 1) * CHAR_W * fs
                    if cur + ww > width and cur > 0:
                        r += 1
                        cur = ww
                    else:
                        cur += ww
                rows += r
            if rows * fs * lh <= max_h:
                return int(fs)
        fs -= 2
    return int(min_fs)


def _emph(words_list: list[str]) -> list[str]:
    out = []
    for p in words_list:
        out += [w.strip(".,!?:;").lower() for w in p.split()]
    return out


@dataclass
class Built:
    project: Path
    total: float
    timeline: list[dict]
    fps: int = 30
    loudness: dict | None = None
    metrics: dict | None = None


def resolve_fps(sb: Storyboard, intensity: str | None = None, fps: int | None = None) -> int:
    """Explicit fps wins, then the storyboard's, then the intensity default."""
    val = fps or sb.fps or styles.get_intensity(intensity or sb.intensity).fps
    if val not in (30, 60):
        raise ValueError("fps must be 30 or 60")
    return int(val)


def build(sb: Storyboard, brand: Brand, out_dir: Path, log=print, no_voice: bool = False, safe_zone: str = "social",
          style: str | None = None, intensity: str | None = None, fps: int | None = None,
          quality: str = "looks") -> Built:
    inten = styles.get_intensity(intensity or sb.intensity)
    profile = styles.combine(style or sb.style, inten.id)
    out_fps = resolve_fps(sb, inten.id, fps)
    fmt = sb.format
    W, H = SIZES[fmt]
    proj = out_dir / "project"
    if proj.exists():
        shutil.rmtree(proj)
    (proj / "assets").mkdir(parents=True)
    (proj / "vendor").mkdir()
    (proj / "fonts").mkdir()
    cache = out_dir.parent / ".cache" if out_dir.parent.name else out_dir / ".cache"
    cache.mkdir(parents=True, exist_ok=True)

    shutil.copy(NODE_MODULES / "gsap/dist/gsap.min.js", proj / "vendor/gsap.min.js")
    fonts = []
    font_specs = [
        (brand.font_display, "Display"),
        (brand.font_body, "Body"),
        (brand.font_mono, "Mono"),
    ]
    for fam_key, fam_name in font_specs:
        pkg = NODE_MODULES / "@fontsource" / fam_key / "files"
        for wt in (400, 500, 600, 700, 800):
            f = pkg / f"{fam_key}-latin-{wt}-normal.woff2"
            if f.exists():
                shutil.copy(f, proj / "fonts" / f.name)
                fonts.append({"family": fam_name, "src": f"fonts/{f.name}", "weight": wt})

    logo_src = ""
    if brand.logo and (brand.root / brand.logo).is_file():
        shutil.copy(brand.root / brand.logo, proj / "assets" / "logo.png")
        logo_src = "assets/logo.png"

    safe = SAFE[safe_zone][fmt]
    u = min(W, H) / 1080
    has_inline_math = any(
        "$" in (getattr(sc, f, "") or "")
        for sc in sb.scenes
        for f in ("text", "sub", "highlight", "hook_text", "overlay_label")
    )
    has_learn = any(sc.type in ("sim3d", "eqcard", "split", "math2d") for sc in sb.scenes) or has_inline_math
    learn_band = (
        learn_registry.LEARN_BANDS["social" if safe_zone == "social" else "full"]
        if fmt == "portrait"
        else {
            "top_card": (round(H * 0.08), round(H * 0.44)),
            "subject": (round(H * 0.46), round(H * 0.84)),
            "caption": (round(H * 0.85), round(H * 0.93)),
            "hud": (round(H * 0.94), round(H * 0.98)),
            "margin": (safe["l"], safe["r"]),
        }
    )
    learn_tpl_ids: list[str] = []
    for sc in sb.scenes:
        if sc.type == "sim3d":
            learn_tpl_ids.append(sc.template)
        elif sc.type == "split":
            learn_tpl_ids.append(sc.sim.template)
    if has_learn and not learn_tpl_ids:
        learn_tpl_ids.append("_core")
    learn_bundles = package_learn_assets(learn_tpl_ids, proj, cache, log=log) if learn_tpl_ids else []

    hud_enabled = bool(sb.chapter_hud and inten.id != "calm")
    hud_h = round(68 * u) if hud_enabled else 0
    content_w = W - safe["l"] - safe["r"]
    full_h = H - safe["t"] - safe["b"] - hud_h   # scenes without captions
    content_h = full_h - safe["cap"]            # scenes with captions

    # ------------------------------------------------ voice + timing
    vox = sb.voice or brand.voice
    if has_learn and style is None and sb.speed == 1.05:
        eff_speed = 1.17
    else:
        eff_speed = max(0.7, min(1.4, profile.voice_speed if sb.speed == 1.05 or style is not None else sb.speed))
    eff_pronounce = {**voice.LEARN_PRONOUNCE, **brand.pronounce} if has_learn else brand.pronounce
    cap_mode = "learn" if (sb.captions == "learn" or (sb.captions is True and has_learn)) else ("off" if sb.captions is False else "default")
    reveal_idx = next((idx_r for idx_r, sc_r in enumerate(sb.scenes) if getattr(sc_r, "is_reveal", False)), None)
    if reveal_idx is None and has_learn and len(sb.scenes) >= 4:
        reveal_idx = len(sb.scenes) - 2
    if not no_voice and any(sc.narration for sc in sb.scenes):
        log(f"[voice] synthesizing narration ({vox}, speed={eff_speed:.2f})")
    t = 0.0
    items: list[dict] = []
    voice_clips: list[tuple[float, Path]] = []
    caption_words: list[tuple[str, float, float, int]] = []  # word, start, end, scene index
    first_spoken_word_s: float | None = None
    _HOOK_OFFSETS = {
        "tower_com": 1.4,
        "loss_surface_ball": 1.1,
        "bridge_load": 1.4,
        "classifier_boundary": 1.2,
        "embedding_space": 1.3,
    }
    for i, sc in enumerate(sb.scenes):
        line = (
            voice.synth(
                sc.narration,
                vox,
                eff_speed,
                cache / "voice",
                eff_pronounce,
                emphasis=getattr(sc, "emphasis", None),
            )
            if (sc.narration and not no_voice)
            else voice.Line(sc.narration, None, 0.0)
        )
        if sc.narration and not no_voice and line.timing_source == "estimated":
            log(f"[voice] WARNING: scene {i} using estimated word timings (upgrade kokoro model for native timings)")
        if no_voice and sc.narration:  # silent preview: estimate duration from words
            line.duration = len(sc.narration.split()) / (2.6 * eff_speed)
            line.words = voice._word_times(sc.narration, line.duration)
        if has_learn:
            if i == 0:
                lead = 0.08  # First spoken word lands well inside <= 0.30s
                gap = 0.10
            elif reveal_idx is not None and i == reveal_idx:
                lead = 0.50  # One deliberate 0.60s beat (0.10 prev gap + 0.50 lead) right before reveal
                gap = 0.11
            else:
                lead = 0.12  # No dead air (<= 0.23s pause total between scenes)
                gap = 0.11
        else:
            lead = (0.12 if i == 0 else LEAD) * profile.duration_mult
            gap = GAP * profile.duration_mult
        min_d = MIN_DUR[sc.type] * (profile.duration_mult if not has_learn else 1.0)
        if has_learn and i == 0 and sc.type in ("hook", "kinetic") and (0 < sc.min_duration <= 2.0 or (sc.min_duration == 0 and line.duration <= 1.3)):
            min_d = min(min_d, 1.5)
        if has_learn and i == len(sb.scenes) - 1 and sc.type == "statement":
            min_d = min(min_d, 2.8)
        dur_hint = getattr(sc, "duration_hint", 0.0) or (getattr(sc.sim, "duration_hint", 0.0) if sc.type == "split" else 0.0)
        dur = max(min_d, sc.min_duration, dur_hint, lead + line.duration + gap)
        if has_learn and getattr(sb, "loop_ending", True) and len(sb.scenes) >= 3 and i == len(sb.scenes) - 1:
            dur = max(dur, lead + line.duration + 0.30)
        if sc.type == "cta":
            dur += END_HOLD * profile.duration_mult

        # Event sync: align template event timestamps to spoken word start time (±1 frame) without speeding physics.
        sim_sc = sc.sim if sc.type == "split" else (sc if sc.type == "sim3d" else None)
        synced_params = dict(sim_sc.params) if sim_sc else None
        use_hook_offset = bool(
            has_learn
            and i == 0
            and sim_sc is not None
            and (getattr(sc, "hook_text", "") or getattr(sc, "is_hook", False))
            and (sb.captions == "learn" or bool(getattr(sc, "emphasis", None)) or len(sb.scenes) >= 4)
        )
        hook_offset = _HOOK_OFFSETS.get(sim_sc.template, 1.0) if use_hook_offset else 0.0
        if hook_offset > 0 and synced_params is not None:
            if sim_sc.template == "tower_com":
                sl_start = min(float(synced_params.get("slide_start", 0.2)), 0.25)
                sl_end = max(sl_start + 0.8, min(float(synced_params.get("slide_end", 2.0)), 2.0))
                synced_params["slide_start"] = sl_start
                synced_params["slide_end"] = sl_end
                # Start Frame 0 at u=0.78 (~0.27 overhang when d_max=0.30) with "past the edge, about to tip" active
                hook_offset = round(sl_start + 0.78 * (sl_end - sl_start), 3)
                if "release" not in (sim_sc.sync or {}):
                    synced_params["release_at"] = min(8.8, max(sl_end + 0.35, float(synced_params.get("release_at", 4.0)) + hook_offset))
            elif sim_sc.template == "loss_surface_ball":
                synced_params["start_at"] = min(float(synced_params.get("start_at", 0.2)), 0.25)
            elif sim_sc.template == "bridge_load":
                synced_params["move_start"] = min(float(synced_params.get("move_start", 0.2)), 0.25)
            elif sim_sc.template == "classifier_boundary":
                synced_params["sweep_start"] = min(float(synced_params.get("sweep_start", 0.2)), 0.25)
        sync_log: dict[str, dict] = {}
        if sim_sc and sim_sc.sync and line.words and synced_params is not None:
            manifest = learn_registry.get_template(sim_sc.template)
            defaults = {k: v.get("default") for k, v in manifest.get("params", {}).items()}
            for ev_name, word_target in sim_sc.sync.items():
                norm_target = re.sub(r"[^\w-]+", "", word_target.lower())
                hit = next(((w, a, b) for w, a, b in line.words if re.sub(r"[^\w-]+", "", w.lower()) == norm_target), None)
                if hit:
                    word_t = lead + hit[1]
                    if ev_name == "release":
                        p_specs = manifest.get("params", {})
                        rel_max = float(p_specs.get("release_at", {}).get("max", 8.8))
                        end_max = float(p_specs.get("slide_end", {}).get("max", 8.0))
                        sl_start = float(synced_params.get("slide_start", defaults.get("slide_start", 0.8)))
                        sl_base_end = float(synced_params.get("slide_end", defaults.get("slide_end", 3.8)))
                        target_rel = min(rel_max, max(sl_start + 0.5 + hook_offset, round(word_t + hook_offset, 4)))
                        if hook_offset > 0:
                            target_rel = min(rel_max, max(sl_base_end + 0.25, target_rel))
                        synced_params["release_at"] = target_rel
                        synced_params["slide_end"] = round(min(end_max, sl_base_end, max(sl_start + 0.4, target_rel - 0.12)), 4)
                        dur = max(dur, (target_rel - hook_offset) + 2.5)
                        sync_log[ev_name] = {"word": hit[0], "word_t": round(word_t, 4), "event_t": round(target_rel - hook_offset, 4)}
                        log(f"[sync] {sim_sc.template}.{ev_name} -> '{hit[0]}' at {target_rel - hook_offset:.3f}s")
                    else:
                        at_key = f"{ev_name}_at"
                        if at_key in manifest.get("params", {}):
                            ev_val = round(word_t + hook_offset, 4)
                            synced_params[at_key] = ev_val
                            dur = max(dur, round(word_t, 4) + 2.0)
                            sync_log[ev_name] = {"word": hit[0], "word_t": round(word_t, 4), "event_t": round(word_t, 4)}
                            log(f"[sync] {sim_sc.template}.{ev_name} -> '{hit[0]}' at {word_t:.3f}s")
                        else:
                            sync_log[ev_name] = {"word": hit[0], "word_t": round(word_t, 4)}
        beat_times: dict[str, float] = {}
        if sc.type == "math2d" and sc.sync and line.words:
            manifest = learn_registry.get_manim_template(sc.template)
            valid_beats = set(manifest.get("beats", []))
            for beat_name, word_target in sc.sync.items():
                if beat_name not in valid_beats:
                    continue
                norm_target = re.sub(r"[^\w-]+", "", word_target.lower())
                hit = next(((w, a, b) for w, a, b in line.words if re.sub(r"[^\w-]+", "", w.lower()) == norm_target), None)
                if hit:
                    beat_t = round(lead + hit[1], 4)
                    beat_times[beat_name] = beat_t
                    dur = max(dur, beat_t + 1.4)
                    sync_log[beat_name] = {"word": hit[0], "word_t": beat_t, "beat_t": beat_t}
                    log(f"[sync] math2d.{sc.template}.{beat_name} -> '{hit[0]}' at {beat_t:.3f}s")

        vo_start = t + lead
        if first_spoken_word_s is None and line.words:
            first_spoken_word_s = round(vo_start + float(line.words[0][1]), 3)
        if line.wav:
            voice_clips.append((vo_start, line.wav))
        if sc.type in CAPTION_TYPES and cap_mode != "off":
            for w, a, b in line.words:
                caption_words.append((w, vo_start + a, vo_start + b, i))
        items.append({"scene": sc, "t0": t, "dur": dur, "vo_start": vo_start, "vo_dur": line.duration,
                      "synced_params": synced_params, "hook_offset": hook_offset,
                      "beat_times": beat_times, "sync": sync_log})
        t += dur
    total = round(t, 3)
    log(f"[compose] {len(items)} scenes, {total:.1f}s, voice={vox}, style={profile.id}, intensity={inten.id}, fps={out_fps}")

    # ------------------------------------------------ scene layout
    env = Environment(loader=FileSystemLoader(str(TPL)), autoescape=select_autoescape(["html", "j2"]))
    macros = env.get_template("scenes.html.j2").module
    html_parts, js_parts, timeline = [], [], []
    # Pre-resolve transitions so outgoing scene clipdur matches incoming scene transition cleanly (zero dead frames or ghosting)
    resolved_trans: list[str] = []
    for i, it in enumerate(items):
        sc = it["scene"]
        eff_t = profile.default_transition if (style is not None and sc.transition == "whip" and profile.default_transition != "whip") else sc.transition
        resolved_trans.append("cut" if i == 0 else eff_t)

    for i, it in enumerate(items):
        sc = it["scene"]
        s = sc.model_dump()
        last = i == len(items) - 1
        typ = sc.type
        caps = sb.captions and typ in CAPTION_TYPES and bool(sc.narration)
        nxt_trans = "cut" if last else resolved_trans[i + 1]
        if last:
            out_overlap = 0.0
        elif nxt_trans == "fade":
            out_overlap = min(0.25, profile.transition_dur) + 0.02
        elif nxt_trans == "cut":
            out_overlap = 0.03
        else:
            out_overlap = min(0.28, profile.transition_dur)
        # Use 2 tracks per scene (1,3,5,...) so child <video> clips (track+1) never collide with the next scene!
        s.update(
            id=f"s{i}",
            t0=it["t0"],
            dur=it["dur"],
            clipdur=round(it["dur"] + out_overlap, 3),
            z=10 + i,
            track=1 + i * 2,
            caps=caps,
            hook_text_html=render_inline_math_html(sc.hook_text, sc.caption_latex, spoken_symbols=has_learn) if sc.hook_text else "",
            overlay_label_html=render_inline_math_html(sc.overlay_label, sc.caption_latex, spoken_symbols=has_learn) if sc.overlay_label else "",
            overlay_latex=_norm_katex(sc.overlay_latex),
        )
        avail_h = content_h if caps else full_h
        if typ == "hook":
            s["fs"] = fit_font(sc.lines, 168 * u * profile.hook_scale, content_w, avail_h * 0.9, lh=1.18, min_fs=36, single_line=True)
            s["emph_words"] = _emph(sc.emphasis)
        elif typ == "pain":
            s["fs"] = fit_font([sc.title], 92 * u, content_w, 260 * u)
            s["step"] = 0.2
            s["strike_at"] = it["t0"] + 0.35 + len(sc.items) * 0.2 + 0.5
        elif typ == "stat":
            txt = f"{sc.prefix}{sc.value:.{sc.decimals}f}{sc.suffix}"
            s["fs"] = fit_font([txt], 300 * u, content_w, 420 * u)
        elif typ == "brand":
            s["logo"] = logo_src
            s["brand_name"] = brand.name
            s["wordmark"] = brand.wordmark
        elif typ == "features":
            s["fs"] = fit_font([sc.title], 86 * u, content_w, 220 * u)
            s["icons"] = {k: _svg(v) for k, v in ICONS.items()}
            c = brand.colors
            s["icolors"] = [c.primary, c.accent2, c.accent, c.ink]
        elif typ == "cta":
            s["fs"] = fit_font([sc.headline], 110 * u, content_w, 360 * u)
            s["logo"] = logo_src
            s["emph_words"] = []
            s["pulses"] = max(1, int((it["dur"] - 1.9) / 0.5) - 1)
            s["btn_ink"] = _contrast_ink(brand.colors.primary)
        elif typ == "kinetic":
            s.update(_kinetic_layout(sc, inten, content_w, avail_h, u))
        elif typ == "ui":
            ui_lay = _ui_layout(sc, brand, inten, fmt, content_w, avail_h, u)
            if has_learn:  # Never mix light/dark plates inside a single Lesson short
                ui_lay["plate"] = f"plate-{brand.theme}"
            s.update(ui_lay)
        elif typ == "chaos":
            s.update(_chaos_layout(sc, inten, content_w, avail_h, u))
        elif typ == "statement":
            st_lay = _statement_layout(sc, content_w, avail_h, u, spoken_symbols=has_learn)
            if has_learn:
                st_lay["brackets"] = False
            s.update(st_lay)
        elif typ == "sim3d":
            s.update(_sim3d_layout(sc, learn_band, out_fps, inten, params_override=it.get("synced_params"), hook_offset=it.get("hook_offset", 0.0)))
        elif typ == "eqcard":
            s.update(_eqcard_layout(sc, learn_band, content_w, u))
        elif typ == "split":
            s.update(_split_layout(sc, brand, inten, fmt, learn_band, out_fps, content_w, u, params_override=it.get("synced_params"), hook_offset=it.get("hook_offset", 0.0)))
        elif typ == "screen":
            s.update(_screen_layout(sc, brand, proj, W, H, u, content_w, avail_h, fmt, it["t0"], round(it["dur"] + out_overlap, 3)))
            s["emph_words"] = []
        elif typ == "chart":
            s["fs"] = fit_font([sc.headline], 86 * u, content_w, 220 * u)
            s.update(_chart_svg(sc, brand))
        elif typ == "manim":
            log("[manim] drawing concept scene")
            box = dict(l=safe["l"], r=W - safe["r"], t=safe["t"], b=H - safe["b"] - (safe["cap"] if caps else 0))
            clip = manim_scenes.render(sc, s["clipdur"], W, H, brand, cache / "manim", log=log, box=box, hold_from=it["dur"] * 0.62)
            dst = proj / "assets" / f"manim_{i}.mp4"
            shutil.copy(clip, dst)
            s["src"] = f"assets/{dst.name}"
        elif typ == "math2d":
            log(f"[math2d] rendering '{sc.template}'")
            clip, math_summary = learn_manim_runner.render_math2d(
                sc.template,
                sc.params,
                s["clipdur"],
                W,
                H,
                cache / "math2d",
                fps=out_fps,
                quality=quality,
                safe_zone=safe_zone,
                has_caps=caps,
                beat_times=it.get("beat_times"),
                bg_color=brand.colors.bg,
                is_hook=(has_learn and i == 0),
                log=log,
            )
            dst = proj / "assets" / f"math2d_{i}.mp4"
            shutil.copy(clip, dst)
            s["src"] = f"assets/{dst.name}"
            s["math_summary"] = math_summary
            bt = it.get("beat_times") or {}
            s["punch_times"] = sorted(
                {round(it["t0"] + float(bt[k]), 3) for k in ("transform_start", "show_eigen", "show_derivation", "converge", "project") if k in bt}
                or ({round(it["t0"] + min(2.2, it["dur"] * 0.45), 3)} if it["dur"] > 3.5 else set())
            )
        s["is_hook"] = bool(has_learn and i == 0)
        html_parts.append(str(getattr(macros, f"{typ}_html")(s)))
        js = str(getattr(macros, f"{typ}_js")(s))
        # Scene transitions: cross-dissolves capped at <= 0.25s, outgoing scene hidden cleanly so zero text ever ghosts!
        eff_trans = resolved_trans[i]
        tdur = min(0.25, profile.transition_dur) if (has_learn or eff_trans == "fade") else profile.transition_dur
        if i > 0:
            prev_id = f"#s{i - 1}"
            t_cut = it["t0"]
            if eff_trans == "zoom":
                js += f'\n  tl.set("{prev_id}", {{ opacity: 0, visibility: "hidden" }}, {t_cut + 0.04:.3f});'
                js += f'\n  tl.fromTo("#s{i}", {{ scale: 1.12, opacity: 0 }}, {{ scale: 1, opacity: 1, duration: {tdur:.2f}, ease: "power3.out" }}, {t_cut:.3f});'
            elif eff_trans == "fade":
                fade_d = min(0.22, max(0.16, tdur))
                half_d = round(fade_d * 0.50, 3)
                in_start = round(t_cut + half_d * 0.35, 3)
                # Fast cross-dissolve (<= 0.22s total) with minimal overlap so frames never dip dark between scenes
                js += f'\n  tl.to("{prev_id}", {{ opacity: 0, duration: {half_d:.3f}, ease: "power2.in" }}, {t_cut:.3f});'
                js += f'\n  tl.set("{prev_id}", {{ visibility: "hidden" }}, {t_cut + half_d:.3f});'
                js += f'\n  tl.set("#s{i}", {{ opacity: 0 }}, 0);'
                js += f'\n  tl.fromTo("#s{i}", {{ opacity: 0 }}, {{ opacity: 1, duration: {fade_d - half_d * 0.35:.3f}, ease: "power1.out" }}, {in_start:.3f});'
            elif eff_trans == "whip":
                # Whip bar covers 100% of frame at t_cut: swap scenes cleanly beneath the opaque whip bar
                js += f'\n  tl.set("{prev_id}", {{ opacity: 0, visibility: "hidden" }}, {t_cut:.3f});'
                js += f'\n  tl.set("#s{i}", {{ opacity: 0 }}, 0);'
                js += f'\n  tl.set("#s{i}", {{ opacity: 1 }}, {t_cut:.3f});'
            else:  # cut
                js += f'\n  tl.set("{prev_id}", {{ opacity: 0, visibility: "hidden" }}, {t_cut:.3f});'
        js_parts.append(js)
        timeline.append({"i": i, "type": typ, "t0": round(it["t0"], 3), "dur": round(it["dur"], 3),
                         "narration": sc.narration, "transition": eff_trans, "sync": it.get("sync", {})})

    # opaque backgrounds so overlapping clips never show through
    css_bg = "\n".join(f"#s{i} {{ background: var(--bg); }}" for i, it in enumerate(items) if it["scene"].type not in ("manim", "math2d", "sim3d", "split"))

    # ------------------------------------------------ whips
    colors = [brand.colors.primary, brand.colors.ink, brand.colors.accent2]
    whips = []
    for i, it in enumerate(items[1:], 1):
        eff_trans = timeline[i]["transition"]
        if eff_trans == "whip":
            wdur = min(0.30, profile.transition_dur) if has_learn else profile.transition_dur
            whips.append({"start": it["t0"] - wdur / 2, "dur": wdur, "color": colors[len(whips) % 3]})
    whoosh_times = [it["t0"] for i, it in enumerate(items[1:], 1) if timeline[i]["transition"] in ("whip", "zoom")]

    # Optional loop ending: final 0.24s smoothly reprises Frame 0 of the opening visual scene
    if has_learn and getattr(sb, "loop_ending", True) and len(items) >= 3 and items[0]["scene"].type in ("split", "sim3d", "math2d"):
        t_rep = max(0.2, total - 0.24)
        last_id = f"#s{len(items) - 1}"
        js_parts.append(
            f'  tl.to("{last_id}", {{ opacity: 0, duration: 0.10, ease: "power1.in" }}, {t_rep:.3f});\n'
            f'  tl.set("#s0", {{ zIndex: 55, visibility: "visible", opacity: 0 }}, {t_rep:.3f});\n'
            f'  tl.call(() => {{ if (window.__hookReprise) window.__hookReprise(); var v = document.getElementById("s0_v"); if (v) v.currentTime = 0; }}, null, {t_rep:.3f});\n'
            f'  tl.to("#s0", {{ opacity: 1, duration: 0.12, ease: "power1.out" }}, {t_rep:.3f});'
        )

    # ------------------------------------------------ captions
    cap_style = getattr(sb, "caption_style", "punchy") if has_learn else "classic"
    cap_html, cap_js = _captions(
        caption_words, items, brand, cap_anim=profile.caption_anim,
        trans_dur=profile.transition_dur, cap_mode=cap_mode, cap_style=cap_style,
    )

    # ------------------------------------------------ chapter HUD (no floating particle dust by default)
    hud_data = _chapter_hud(items, sb, inten) if hud_enabled else None
    particles = []

    # ------------------------------------------------ pacing + event-timed SFX + audio
    sfx_events = _collect_learn_sfx_events(items) if has_learn else []
    visual_events, max_visual_gap_s = _collect_visual_events_and_max_gap(items, total)
    reveal_t0 = items[reveal_idx]["t0"] if (reveal_idx is not None and reveal_idx < len(items)) else 0.0
    reveal_pct = round((reveal_t0 / max(1e-6, total)) * 100.0, 1) if reveal_idx is not None else 0.0

    log("[compose] mixing audio and building project")
    audio_src = ""
    loudness: dict[str, float] | None = None
    if voice_clips or sb.music != "none":
        music_file = brand.root / "music" / sb.music if sb.music not in ("auto", "none") else None
        mix_wav = proj / "assets" / "mix.wav"
        audio.mix(
            total,
            voice_clips,
            whoosh_times,
            mix_wav,
            music=sb.music,
            music_file=music_file,
            music_level=profile.music_level,
            duck_to=profile.duck_to,
            mood="curious" if has_learn and profile.id == "clear" else profile.music_mood,
            sfx_events=sfx_events,
            sfx_level=getattr(sb, "sfx", "subtle"),
        )
        audio_src = "assets/mix.wav"
        loudness = audio.measure_loudness(mix_wav)

    retention_metrics = {
        "first_spoken_word_s": first_spoken_word_s,
        "max_visual_gap_s": max_visual_gap_s,
        "reveal_t0": round(reveal_t0, 2),
        "reveal_pct": reveal_pct,
        "visual_events_count": len(visual_events),
        "sfx_events_count": len(sfx_events),
        "hook_type": getattr(sb, "hook_type", "question"),
        "loop_ending": bool(getattr(sb, "loop_ending", True)),
        "loudness": loudness,
    }

    base = env.get_template("base.html.j2")
    html = base.render(
        fmt=fmt, W=W, H=H, c=brand.colors, theme=brand.theme,
        fonts=fonts, font_display="Display", font_body="Body", font_mono="Mono",
        safe=safe, total=total, style=profile, inten=inten, fps=out_fps,
        hud=hud_data, hud_h=hud_h, particles=particles,
        has_learn=has_learn, learn_band=learn_band, learn_bundles=learn_bundles,
        scenes_html=Markup("\n".join(str(h) for h in html_parts)), scenes_js=Markup("\n".join(str(j) for j in js_parts)),
        captions_html=Markup(cap_html), captions_js=Markup(cap_js), whips=whips, audio=audio_src,
    )
    html = html.replace("</style>", css_bg + "\n</style>", 1)
    (proj / "index.html").write_text(html, encoding="utf-8")
    (proj / "meta.json").write_text(json.dumps({"id": "promo", "name": sb.title}), encoding="utf-8")
    (proj / "hyperframes.json").write_text(json.dumps({"name": "promo"}), encoding="utf-8")
    (out_dir / "timeline.json").write_text(
        json.dumps({"total": total, "scenes": timeline, "metrics": retention_metrics}, indent=1),
        encoding="utf-8",
    )
    return Built(proj, total, timeline, out_fps, loudness=loudness, metrics=retention_metrics)


def _screen_layout(sc, brand: Brand, proj: Path, W, H, u, content_w, content_h, fmt, t0, clipdur) -> dict:
    src_path = brand.root / "screens" / sc.asset
    if not src_path.exists():
        raise FileNotFoundError(f"screen asset not found: {src_path}")
    dst = proj / "assets" / sc.asset
    shutil.copy(src_path, dst)
    iw, ih = Image.open(src_path).size

    if fmt == "landscape":
        head_w = 640 * u
        fs = fit_font([sc.headline], 92 * u, head_w, content_h * 0.6)
        cw = min(W - 2 * 70 * u - head_w - 80 * u, 1120 * u)
        vh = min(content_h - 58 * u, cw * 0.66)
    else:
        fs = fit_font([sc.headline], 84 * u, content_w, 260 * u)
        rows = max(1, math.ceil(len(sc.headline) * CHAR_W * fs / content_w))
        head_h = (70 * u + 26 * u if sc.eyebrow else 0) + rows * fs * 1.04 + 44 * u
        cw = min(content_w + 20 * u, 980 * u)
        vh = max(420 * u, min(content_h - head_h - 58 * u - 10 * u, 1000 * u))

    # camera: fit whole screenshot to width first, then push into the focus region
    s0 = cw / iw
    x0, y0 = 0.0, (vh - ih * s0) / 2
    d = {"fs": fs, "cw": round(cw), "vh": round(vh), "iw": iw, "ih": ih, "src": f"assets/{sc.asset}",
         "url": brand.url or brand.name, "s0": round(s0, 4), "x0": round(x0, 1), "y0": round(y0, 1),
         "has_focus": bool(sc.focus), "cam_at": t0 + 1.05, "callout": sc.callout}
    if sc.focus:
        f = sc.focus
        fw, fh = f.w * iw, f.h * ih
        s1 = min(cw / fw, vh / fh) * 0.84
        s1 = max(s0, min(s1, 1.75))
        cxf, cyf = (f.x + f.w / 2) * iw, (f.y + f.h / 2) * ih
        x1 = cw / 2 - cxf * s1
        y1 = vh / 2 - cyf * s1
        # keep the image covering the viewport where it can
        x1 = min(0, max(cw - iw * s1, x1)) if iw * s1 >= cw else (cw - iw * s1) / 2
        y1 = min(0, max(vh - ih * s1, y1)) if ih * s1 >= vh else (vh - ih * s1) / 2
        drift = max(0.5, clipdur - (d["cam_at"] - t0) - 1.25)
        s2 = s1 * 1.035
        x2 = x1 - cxf * (s2 - s1)
        y2 = y1 - cyf * (s2 - s1)
        pad = 14 / s1
        rx, ry, rw, rh = f.x * iw - pad, f.y * ih - pad, fw + 2 * pad, fh + 2 * pad
        # callout above the ring (or below if no room), clamped to the viewport
        ring_top = y1 + ry * s1
        ring_bottom = y1 + (ry + rh) * s1
        callout_h = 70 * u
        cy = ring_top - callout_h - 18 * u if ring_top - callout_h - 18 * u > 16 * u else min(vh - callout_h - 16 * u, ring_bottom + 18 * u)
        est_w = len(sc.callout) * 0.6 * 34 * u + 56 * u
        cx = min(max(16 * u, x1 + rx * s1), cw - est_w - 16 * u)
        d.update(s1=round(s1, 4), x1=round(x1, 1), y1=round(y1, 1), s2=round(s2, 4), x2=round(x2, 1), y2=round(y2, 1),
                 drift=drift, rx=round(rx, 1), ry=round(ry, 1), rw=round(rw, 1), rh=round(rh, 1),
                 rb=round(7 / s1, 2), rr=round(22 / s1, 1), cx=round(cx), cy=round(max(16 * u, cy)))
    return d


def _chart_svg(sc, brand: Brand) -> dict:
    Wc, Hc, pl, pb, pt = 848, 520, 20, 70, 60
    vals = sc.values
    vmax = max(vals) * 1.15 or 1
    n = len(vals)
    c = brand.colors
    out = [f'<svg viewBox="0 0 {Wc} {Hc}" xmlns="http://www.w3.org/2000/svg">',
           f'<defs><linearGradient id="ga" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c.primary}" stop-opacity=".28"/><stop offset="1" stop-color="{c.primary}" stop-opacity="0"/></linearGradient></defs>']
    for k in range(4):
        y = pt + (Hc - pb - pt) * k / 3
        out.append(f'<line x1="{pl}" x2="{Wc - pl}" y1="{y:.1f}" y2="{y:.1f}" stroke="{c.ink}" stroke-opacity=".08" stroke-width="2"/>')
    xs = [pl + 40 + (Wc - 2 * pl - 80) * (k / (n - 1) if n > 1 else 0.5) for k in range(n)]
    ys = [Hc - pb - (Hc - pb - pt) * v / vmax for v in vals]
    fmtv = lambda v: (f"{v:.0f}" if float(v).is_integer() else f"{v:.1f}") + sc.unit
    plen = 0.0
    if sc.kind == "line":
        d = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in zip(xs, ys))
        plen = sum(math.dist((xs[k], ys[k]), (xs[k + 1], ys[k + 1])) for k in range(n - 1)) + 2
        out.append(f'<path class="area" d="{d} L{xs[-1]:.1f},{Hc - pb} L{xs[0]:.1f},{Hc - pb} Z" fill="url(#ga)"/>')
        out.append(f'<path class="line" d="{d}" fill="none" stroke="{c.primary}" stroke-width="9" stroke-linecap="round" stroke-linejoin="round" stroke-dasharray="{plen:.1f}"/>')
        for x, y, v in zip(xs, ys, vals):
            out.append(f'<circle class="pt" cx="{x:.1f}" cy="{y:.1f}" r="13" fill="{c.card}" stroke="{c.primary}" stroke-width="7"/>')
            out.append(f'<text class="vl" x="{x:.1f}" y="{y - 30:.1f}" text-anchor="middle" font-family="Display" font-weight="700" font-size="34" fill="{c.ink}">{fmtv(v)}</text>')
    else:
        bw = (Wc - 2 * pl - 80) / n * 0.62
        for k, (x, y, v) in enumerate(zip(xs, ys, vals)):
            col = c.accent if k == n - 1 else c.primary
            out.append(f'<rect class="bar" x="{x - bw / 2:.1f}" y="{y:.1f}" width="{bw:.1f}" height="{Hc - pb - y:.1f}" rx="14" fill="{col}"/>')
            out.append(f'<text class="vl" x="{x:.1f}" y="{y - 18:.1f}" text-anchor="middle" font-family="Display" font-weight="700" font-size="34" fill="{c.ink}">{fmtv(v)}</text>')
    for x, lab in zip(xs, sc.labels):
        out.append(f'<text x="{x:.1f}" y="{Hc - pb + 46}" text-anchor="middle" font-family="Body" font-weight="500" font-size="28" fill="{c.muted}">{_esc(lab)}</text>')
    out.append("</svg>")
    return {"svg": "".join(out), "plen": round(plen, 1)}


def _contrast_ink(hex_color: str) -> str:
    h = hex_color.lstrip("#")
    if len(h) != 6:
        return "#ffffff"
    r, g, b = int(h[0:2], 16) / 255, int(h[2:4], 16) / 255, int(h[4:6], 16) / 255
    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return "#0B1117" if lum > 0.45 else "#ffffff"


def _kinetic_layout(sc, inten: styles.IntensityProfile, content_w: float, avail_h: float, u: float) -> dict:
    eff = sc.effect if sc.effect in inten.kinetic_effects else "reveal"
    words = sc.text.split()
    single = [sc.text]
    stacked = words if len(words) <= 3 else [" ".join(words[:2]), " ".join(words[2:])]
    fs_one = fit_font(single, 240 * u, content_w, avail_h * 0.72, lh=1.02, min_fs=42, single_line=True)
    fs_stack = fit_font(stacked, 220 * u, content_w, avail_h * 0.72, lh=1.04, min_fs=42, single_line=True)
    if len(stacked) > 1 and fs_stack > fs_one * 1.15:
        lines, fs = stacked, fs_stack
    else:
        lines, fs = single, fs_one
    return {"effect": eff, "k_lines": lines, "fs": fs}


def _ui_layout(sc, brand: Brand, inten: styles.IntensityProfile, fmt: str, content_w: float, avail_h: float, u: float) -> dict:
    n = len(sc.components)
    cols = 1
    if fmt == "landscape":
        cols = n if n <= 3 else 2
    elif fmt == "square":
        cols = 2 if n >= 2 else 1
    else:
        cols = 2 if n >= 3 else 1
    fs = fit_font([sc.title], 64 * u, content_w, 120 * u, min_fs=34) if sc.title else 48
    conns = [[a, b] for a, b in sc.connections if 0 <= a < n and 0 <= b < n and a != b]
    active = sc.active if (sc.active is not None and 0 <= sc.active < n) else None
    is_light = (sc.surface == "light") or (sc.surface == "auto" and brand.theme == "light")
    return {
        "fs": fs,
        "cols": cols,
        "conns": conns,
        "active_idx": active,
        "perspective": inten.perspective,
        "plate_class": "plate-light" if is_light else "plate-dark",
        "compact": (cols >= 3) or (fmt == "portrait" and n >= 3),
        # Components were authored for ~1x; scale them up so they fill the frame and stay readable.
        "scale": ({1: 1.75, 2: 1.5, 3: 1.25}.get(cols, 1.2) if fmt == "landscape" else (1.3 if cols == 1 else 1.1)),
    }


def _chaos_layout(sc, inten: styles.IntensityProfile, content_w: float, avail_h: float, u: float) -> dict:
    n = len(sc.labels)
    calm = inten.id == "calm"
    chips = []
    for k, label in enumerate(sc.labels):
        # Deterministic scatter around stage center while respecting bounds.
        angle = k * 2.399963 + 0.55
        radius_x = 0.16 + 0.22 * ((k % 3) / 2)
        radius_y = 0.14 + 0.20 * (((k + 1) % 3) / 2)
        dx = math.cos(angle) * content_w * radius_x
        dy = math.sin(angle) * avail_h * radius_y
        rot = 0 if calm else round((math.sin(k * 1.9) * 14), 1)
        scale = 1.0 if calm else round(0.88 + 0.26 * ((k % 4) / 3), 2)
        chips.append({"label": label, "dx": round(dx, 1), "dy": round(dy, 1), "rot": rot, "scale": scale})
    fs = fit_font([sc.title], 64 * u, content_w, 120 * u, min_fs=34) if sc.title else 48
    return {"chips": chips, "fs": fs, "calm": calm}


_INLINE_TEX_RE = re.compile(r"\$([^$]+)\$")


def render_inline_math_html(text: str, extra_map: dict[str, str] | None = None, spoken_symbols: bool = True) -> Markup:
    """Render inline `$...$` LaTeX and spoken symbol names (`x-bar`, `eta`, `lambda`, ...) as KaTeX spans."""
    if not text:
        return Markup("")
    sym_map: dict[str, str] = {}
    if spoken_symbols:
        sym_map.update({k.lower(): v for k, v in learn_registry.SPOKEN_SYMBOL_LATEX.items()})
    if extra_map:
        sym_map.update({str(k).lower(): str(v) for k, v in extra_map.items()})

    sym_pattern = (
        re.compile(
            r"(?<![\\a-zA-Z0-9])("
            + "|".join(re.escape(w) for w in sorted(sym_map, key=len, reverse=True))
            + r")(?![a-zA-Z0-9])",
            re.I,
        )
        if sym_map
        else None
    )

    out_parts: list[str] = []
    pos = 0
    for m in _INLINE_TEX_RE.finditer(text):
        before = text[pos : m.start()]
        out_parts.append(_replace_spoken_symbols(before, sym_map, sym_pattern))
        tex = _norm_katex(m.group(1).strip())
        out_parts.append(f'<span class="cap-katex" data-latex="{_esc(tex)}">{_esc(tex)}</span>')
        pos = m.end()
    out_parts.append(_replace_spoken_symbols(text[pos:], sym_map, sym_pattern))
    return Markup("".join(out_parts))


def _replace_spoken_symbols(chunk: str, sym_map: dict[str, str], sym_pattern: re.Pattern | None) -> str:
    if not chunk:
        return ""
    if not sym_pattern:
        return _esc(chunk)
    res: list[str] = []
    last = 0
    for sm in sym_pattern.finditer(chunk):
        res.append(_esc(chunk[last : sm.start()]))
        raw_tok = sm.group(1)
        tex = sym_map[raw_tok.lower()]
        res.append(f'<span class="cap-katex" data-latex="{_esc(tex)}">{_esc(raw_tok)}</span>')
        last = sm.end()
    res.append(_esc(chunk[last:]))
    return "".join(res)


def _statement_layout(sc, content_w: float, avail_h: float, u: float, spoken_symbols: bool = False) -> dict:
    # Prompt 10: never render bracket accents around math spans (`[$...$]`) in Lesson mode.
    raw_text = re.sub(r"\[(\$[^$]+\$)\]", r"\1", sc.text) if spoken_symbols else sc.text
    clean_for_fit = _INLINE_TEX_RE.sub(lambda m: "x", raw_text)
    fs = fit_font([clean_for_fit], 112 * u, content_w * 0.92, avail_h * 0.62, lh=1.18, min_fs=40)
    pre, mid, post = raw_text, "", ""
    if sc.highlight:
        hl_clean = sc.highlight.strip("[] ")
        idx = raw_text.lower().find(sc.highlight.lower())
        if idx < 0 and hl_clean:
            idx = raw_text.lower().find(hl_clean.lower())
            target_len = len(hl_clean)
        else:
            target_len = len(sc.highlight)
        if idx >= 0:
            end = idx + target_len
            pre, mid, post = raw_text[:idx], raw_text[idx:end].strip("[]"), raw_text[end:]
            if getattr(sc, "brackets", True) and pre.rstrip().endswith("[") and post.lstrip().startswith("]"):
                pre = pre.rstrip()[:-1]
                post = post.lstrip()[1:]
    extra = getattr(sc, "caption_latex", None)
    return {
        "fs": fs,
        "st_pre": pre,
        "st_mid": mid,
        "st_post": post,
        "st_pre_html": render_inline_math_html(pre, extra, spoken_symbols=spoken_symbols),
        "st_mid_html": render_inline_math_html(mid, extra, spoken_symbols=spoken_symbols) if mid else "",
        "st_post_html": render_inline_math_html(post, extra, spoken_symbols=spoken_symbols),
        "text_html": render_inline_math_html(raw_text, extra, spoken_symbols=spoken_symbols),
        "sub_html": render_inline_math_html(sc.sub, extra, spoken_symbols=spoken_symbols) if sc.sub else "",
    }


def _sim3d_layout(
    sc,
    learn_band: dict,
    fps: int,
    inten: styles.IntensityProfile,
    params_override: dict | None = None,
    hook_offset: float = 0.0,
) -> dict:
    cleaned = learn_registry.validate_params(sc.template, params_override if params_override is not None else sc.params)
    manifest = learn_registry.get_template(sc.template)
    rig = sc.camera or (manifest.get("camera", [""])[0] if manifest.get("camera") else "")
    return {
        "sim_template": sc.template,
        "sim_cfg": {
            "template": sc.template,
            "params": cleaned,
            "camera": rig,
            "fps": fps,
            "hook_offset": round(float(hook_offset), 3),
            "calm": inten.id == "calm",
            "band": {
                "subjectTop": learn_band["subject"][0],
                "subjectBottom": learn_band["subject"][1],
            },
        },
    }


def _eqcard_layout(sc, learn_band: dict, content_w: float, u: float, in_split: bool = False) -> dict:
    return {
        "eq_cfg": {
            "title": sc.title,
            "latex": sc.latex,
            "sliders": [x.model_dump() for x in sc.sliders],
            "readouts": [x.model_dump() for x in sc.readouts],
            "status": [x.model_dump() for x in sc.status],
            "static_signals": sc.static_signals,
        },
        "in_split": in_split,
        "card_band": learn_band["top_card"],
    }


def _split_layout(
    sc,
    brand: Brand,
    inten: styles.IntensityProfile,
    fmt: str,
    learn_band: dict,
    fps: int,
    content_w: float,
    u: float,
    params_override: dict | None = None,
    hook_offset: float = 0.0,
) -> dict:
    sim_data = _sim3d_layout(sc.sim, learn_band, fps, inten, params_override=params_override, hook_offset=hook_offset)
    card = sc.card
    card_dict = card.model_dump()
    if card.type == "eqcard":
        card_dict.update(_eqcard_layout(card, learn_band, content_w, u, in_split=True))
    elif card.type == "ui":
        card_dict.update(_ui_layout(card, brand, inten, fmt, content_w, learn_band["top_card"][1] - learn_band["top_card"][0], u))
        card_dict["scale"] = min(card_dict["scale"], 1.05)
    elif card.type == "stat":
        txt = f"{card.prefix}{card.value:.{card.decimals}f}{card.suffix}"
        card_dict["fs"] = fit_font([txt], 180 * u, content_w, 240 * u)
    return {**sim_data, "split_card": card_dict, "card_band": learn_band["top_card"]}


def _chapter_hud(items: list[dict], sb: Storyboard, inten: styles.IntensityProfile) -> dict | None:
    groups: list[dict] = []
    for i, it in enumerate(items):
        raw = (getattr(it["scene"], "chapter", "") or "").strip()
        label = raw or f"part {len(groups) + 1}" if groups or any((getattr(x["scene"], "chapter", "") or "").strip() for x in items) else ""
        if not raw and not label:
            continue
        if groups and groups[-1]["raw"] == raw and raw:
            groups[-1]["end"] = it["t0"] + it["dur"]
            groups[-1]["indices"].append(i)
        elif raw:
            groups.append({"raw": raw, "label": raw, "t0": it["t0"], "end": it["t0"] + it["dur"], "indices": [i]})
    if not groups:
        # chapter_hud=True requested without per-scene labels: synthesize sequential chapters from scene types
        for k, it in enumerate(items):
            groups.append({"raw": f"s{k}", "label": it["scene"].type, "t0": it["t0"], "end": it["t0"] + it["dur"], "indices": [k]})
    total_ch = len(groups)
    chapters = [
        {"num": f"{idx:02d} / {total_ch:02d}", "label": g["label"], "t0": round(g["t0"], 3), "end": round(g["end"], 3)}
        for idx, g in enumerate(groups, 1)
    ]
    rail = list(sb.rail) if sb.rail else [c["label"] for c in chapters[:4]]
    return {"chapters": chapters, "rail": rail}


def _particles(W: int, H: int, u: float, count: int = 28) -> list[dict]:
    pts = []
    for i in range(count):
        x = round(((i * 0.6180339887) % 1.0) * W, 1)
        y = round(((i * 0.381966 + 0.13) % 1.0) * H, 1)
        r = round((2.0 + (i % 3) * 1.4) * u, 1)
        op = round(0.18 + (i % 4) * 0.1, 2)
        dy = round(-(50 + (i % 5) * 28) * u, 1)
        pts.append({"x": x, "y": y, "r": r, "op": op, "dy": dy})
    return pts


_INLINE_WORD_SUBS = re.compile(
    r"(?<=[A-Za-z0-9}])_(max|min|avg|opt|new|old|base|step|edge|prev|next|init|true|pred|loss|grad|blocks)\b"
)


def _norm_katex(tex: str) -> str:
    """Wrap common unbraced multi-letter subscripts (e.g. d_max -> d_{\\text{max}}) for clean KaTeX rendering."""
    if not tex:
        return tex
    return _INLINE_WORD_SUBS.sub(lambda m: f"_{{\\text{{{m.group(1)}}}}}", tex)


def _esc(t: str) -> str:
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _merge_caption_math_words(
    words: list[tuple[str, float, float, int]],
    items,
) -> list[tuple[str, float, float, int, str | None]]:
    """Merge multi-word formula spans/caption_latex phrases into single KaTeX tokens (zero token soup)."""
    out: list[tuple[str, float, float, int, str | None]] = []
    i = 0
    n = len(words)
    while i < n:
        w_txt, a, b, s_idx = words[i]
        sc_obj = items[s_idx]["scene"]
        latex_map = dict(learn_registry.SPOKEN_SYMBOL_LATEX)
        latex_map.update({str(lk).lower(): str(lv) for lk, lv in (getattr(sc_obj, "caption_latex", {}) or {}).items()})

        # Drop standalone lone punctuation tokens emitted by aligners
        if not w_txt.strip(".,;:!?\"'()[] "):
            i += 1
            continue

        # Try longest multi-word phrase match from latex_map within the same scene (up to 4 words)
        matched_multi = False
        for span_len in range(min(4, n - i), 1, -1):
            sub = words[i : i + span_len]
            if any(x[3] != s_idx for x in sub):
                continue
            phrase = " ".join(x[0].strip(",;:!?\"'") for x in sub).lower()
            if phrase in latex_map:
                out.append((" ".join(x[0] for x in sub), sub[0][1], sub[-1][2], s_idx, latex_map[phrase]))
                i += span_len
                matched_multi = True
                break
        if matched_multi:
            continue

        # Collapse spoken equations like "det ( A ) = 3." or "det(A) = 3" into one unified KaTeX span
        low = w_txt.lower().rstrip(".,;:")
        if (low == "det" or low.startswith("det(")) and i + 1 < n and words[i + 1][3] == s_idx:
            # Look ahead through symbols/numbers belonging to an equation (=, (, ), multi-digit/decimal nums, single letters)
            j = i + 1
            while j < min(n, i + 8) and words[j][3] == s_idx:
                nxt_raw = words[j][0].strip(",;:")
                nxt_num = nxt_raw.rstrip(".!?")
                if re.match(r"^(?:[=()+\-*/]|-?\d+(?:\.\d+)?|[A-Za-z]|\([^)]*\)|lambda|eta)$", nxt_num, re.I):
                    j += 1
                    # Stop after the RHS numeric value if sentence ended on this word
                    if re.search(r"[.!?]$", nxt_raw) and "=" in " ".join(x[0] for x in words[i:j]):
                        break
                else:
                    break
            if j > i + 1:
                seg = words[i:j]
                expr = " ".join(x[0].strip(",;:!?") for x in seg)
                if "=" in expr:
                    expr = re.sub(r"\bdet\b", r"\\det", expr)
                    expr = re.sub(r"\blambda\b", r"\\lambda", expr, flags=re.I)
                    expr = re.sub(r"\s+\(", "(", expr)
                    expr = re.sub(r"\(\s+", "(", expr)
                    expr = re.sub(r"\s+\)", ")", expr)
                    expr = re.sub(r"\s*=\s*", " = ", expr)
                    expr = re.sub(r"\.\s*$", "", expr)
                    out.append((expr, seg[0][1], seg[-1][2], s_idx, expr))
                    i = j
                    continue

        bare = w_txt.strip(",;:").strip(".!?\"'()[]").lower()
        tex = latex_map.get(bare)
        if not tex and w_txt.strip(",;:").startswith("$") and w_txt.strip(",;:").rstrip(".!?").endswith("$"):
            raw_t = w_txt.strip(",;:").rstrip(".!?")[1:-1]
            if raw_t:
                tex = raw_t
        out.append((w_txt, a, b, s_idx, tex))
        i += 1
    return out


def _collect_learn_sfx_events(items: list[dict]) -> list[dict]:
    """Derive sample-accurate procedural SFX timestamps from physics params and Manim beat timings."""
    events: list[dict] = [{"t": 0.0, "kind": "hook"}]
    for it in items:
        sc = it["scene"]
        t0 = float(it["t0"])
        dur = float(it["dur"])
        hook_off = float(it.get("hook_offset", 0.0))
        sim_sc = sc.sim if sc.type == "split" else (sc if sc.type == "sim3d" else None)
        if sim_sc is not None:
            p = it.get("synced_params") or sim_sc.params or {}
            if sim_sc.template == "tower_com":
                n_b = int(p.get("n_blocks", 6))
                d_max = float(p.get("d_max", 0.30))
                sl_s = float(p.get("slide_start", 0.8))
                sl_e = float(p.get("slide_end", 3.8))
                rel_t = float(p.get("release_at", 4.0))
                worst_oh = d_max * n_b / 2.0
                if worst_oh > 0.50:
                    u_cross = min(1.0, max(0.0, (0.50 / max(1e-6, worst_oh)) ** 0.5))
                    t_warn = t0 + max(0.05, sl_s + u_cross * max(0.1, sl_e - sl_s) - hook_off)
                    if t_warn < t0 + dur:
                        events.append({"t": round(t_warn, 3), "kind": "warning"})
                    t_thud = t0 + max(0.15, rel_t + 0.45 - hook_off)
                    if t_thud < t0 + dur:
                        events.append({"t": round(t_thud, 3), "kind": "thud", "impact": round(min(1.3, 0.55 + 0.1 * n_b * d_max), 2)})
            elif sim_sc.template == "loss_surface_ball":
                expr = str(p.get("expr", "0.35*x**2 + 1.15*y**2"))
                x, y = float(p.get("x0", 2.5)), float(p.get("y0", 1.8))
                eta = float(p.get("eta", 0.35))
                steps = int(p.get("steps", 8))
                st_at = float(p.get("start_at", 0.9))
                st_dt = float(p.get("step_dt", 0.65))
                prev_f = learn_registry.eval_math_func(expr, x=x, y=y)
                warn_fired = False
                for k in range(1, steps + 1):
                    gx, gy = learn_registry.eval_math_grad(expr, x=x, y=y)
                    x = max(-1e4, min(1e4, x - eta * gx))
                    y = max(-1e4, min(1e4, y - eta * gy))
                    f_new = learn_registry.eval_math_func(expr, x=x, y=y)
                    t_step = t0 + max(0.05, st_at + k * st_dt - hook_off)
                    if t_step < t0 + dur - 0.1:
                        # Pitch rises when loss drops, falls if it diverges
                        pr = max(0.65, 1.0 - 0.05 * k) if f_new > prev_f * 1.02 else min(1.8, 0.92 + 0.08 * k)
                        events.append({"t": round(t_step, 3), "kind": "tick", "pitch": round(pr, 3)})
                        if not warn_fired and f_new > prev_f * 1.04:
                            warn_fired = True
                            events.append({"t": round(t_step, 3), "kind": "warning"})
                    prev_f = f_new
            elif sim_sc.template == "bridge_load":
                load_m = float(p.get("load_mass", 2.4))
                brk = float(p.get("break_load", 2.0))
                if load_m >= brk:
                    t_brk = t0 + max(0.1, float(p.get("move_end", 5.8)) * 0.55 - hook_off)
                    if t_brk < t0 + dur:
                        events.append({"t": round(t_brk, 3), "kind": "warning"})
                        events.append({"t": round(t_brk + 0.15, 3), "kind": "thud", "impact": 1.1})
        elif sc.type == "math2d":
            bt = it.get("beat_times") or {}
            if sc.template in ("linear_transform", "eigenvectors", "circle_to_ellipse"):
                t_tr = t0 + float(bt.get("transform_start", 0.25 if it.get("hook_offset") or t0 < 0.05 else 1.4))
                if t_tr < t0 + dur:
                    events.append({"t": round(t_tr, 3), "kind": "whoosh", "dur": 1.2})
                for aha_key in ("show_values", "show_derivation", "show_det", "show_axes"):
                    if aha_key in bt:
                        events.append({"t": round(t0 + float(bt[aha_key]), 3), "kind": "chime"})
                        break
                else:
                    if dur > 4.0:
                        events.append({"t": round(t0 + min(dur - 0.8, 3.6), 3), "kind": "chime"})
            elif sc.template == "gradient_descent_2d":
                st_at = float(bt.get("start_descent", 1.1))
                n_s = int((sc.params or {}).get("steps", 7))
                step_dt = min(0.55, max(0.28, (dur - 1.6) / max(1, n_s)))
                for k in range(1, n_s + 1):
                    t_step = t0 + st_at + (k - 0.5) * step_dt
                    if t_step < t0 + dur - 0.2:
                        events.append({"t": round(t_step, 3), "kind": "tick", "pitch": round(min(1.8, 0.92 + 0.09 * k), 3)})
                if "converge" in bt:
                    events.append({"t": round(t0 + float(bt["converge"]), 3), "kind": "chime"})
    return events


def _collect_visual_events_and_max_gap(items: list[dict], total: float) -> tuple[list[float], float]:
    """Collect every scene, motion, camera punch-in, tick, and overlay visual change; fail gaps > 3.5s."""
    evs: list[float] = [0.0]
    for idx_i, it in enumerate(items):
        sc = it["scene"]
        t0 = float(it["t0"])
        dur = float(it["dur"])
        hook_off = float(it.get("hook_offset", 0.0))
        evs.append(round(t0, 3))
        if sc.type == "statement":
            evs.append(round(min(total, t0 + 0.32), 3))
            if getattr(sc, "sub", ""):
                evs.append(round(min(total, t0 + min(1.35, dur * 0.42)), 3))
        sim_sc = sc.sim if sc.type == "split" else (sc if sc.type == "sim3d" else None)
        if sim_sc is not None:
            p = it.get("synced_params") or sim_sc.params or {}
            # Continuous camera/card slider readout & simulation keyframes
            step_t = t0 + 1.4
            while step_t < t0 + dur - 0.3:
                evs.append(round(step_t, 3))
                step_t += 1.6
            if sim_sc.template == "tower_com":
                rel_t = float(p.get("release_at", 4.0)) - hook_off
                if 0.0 <= rel_t <= dur:
                    evs.append(round(t0 + rel_t, 3))
            elif sim_sc.template == "loss_surface_ball":
                st_at = float(p.get("start_at", 0.9)) - hook_off
                st_dt = float(p.get("step_dt", 0.65))
                for k in range(1, int(p.get("steps", 8)) + 1):
                    tk = t0 + st_at + k * st_dt
                    if t0 <= tk <= t0 + dur:
                        evs.append(round(tk, 3))
        elif sc.type == "math2d":
            for bt_val in (it.get("beat_times") or {}).values():
                evs.append(round(min(total, t0 + float(bt_val)), 3))
            # Manim draw/transform/derivation milestones inside clip
            step_t = t0 + 1.4
            while step_t < t0 + dur - 0.3:
                evs.append(round(step_t, 3))
                step_t += 1.8
    evs.append(round(total, 3))
    uniq = sorted({round(x, 3) for x in evs if 0.0 <= x <= total})
    max_gap = round(max((b - a for a, b in zip(uniq, uniq[1:])), default=0.0), 3)
    return uniq, max_gap


def _captions(
    words: list[tuple[str, float, float, int]],
    items,
    brand: Brand,
    cap_anim: str = "pop",
    trans_dur: float = 0.45,
    cap_mode: str = "default",
    cap_style: str = "punchy",
) -> tuple[str, str]:
    """Group words into phrase chunks; show each chunk while spoken and highlight active word."""
    if cap_mode == "learn" and cap_style == "punchy":
        max_words, max_chars = 3, 16
    elif cap_mode == "learn":
        max_words, max_chars = 5, 24
    else:
        max_words, max_chars = 3, 17
    merged = (
        _merge_caption_math_words(words, items)
        if cap_mode == "learn"
        else [(w[0], w[1], w[2], w[3], None) for w in words]
    )
    chunks: list[list[tuple[str, float, float, int, str | None]]] = []
    cur: list = []
    for w in merged:
        if cur and (len(cur) >= max_words or sum(len(x[0]) for x in cur) + len(w[0]) > max_chars or w[3] != cur[-1][3]
                    or re.search(r"[.!?,;:]$", cur[-1][0])):
            chunks.append(cur)
            cur = []
        cur.append(w)
    if cur:
        chunks.append(cur)
    html, js = [], []
    c = brand.colors
    if cap_mode == "learn":
        enter_from, enter_ease, enter_dur = "{ opacity: 0, y: 18, scale: 0.98 }", "power3.out", 0.22
    elif cap_anim == "fade":
        enter_from, enter_ease, enter_dur = "{ opacity: 0, y: 8, scale: 0.98 }", "power1.out", 0.16
    elif cap_anim == "slide":
        enter_from, enter_ease, enter_dur = "{ opacity: 0, y: 16, scale: 1 }", "power2.out", 0.12
    else:
        snappy = trans_dur < 0.4
        enter_from = "{ opacity: 0, y: 24, scale: 0.90 }"
        enter_ease = "back.out(2.2)" if snappy else "back.out(2)"
        enter_dur = 0.09 if snappy else 0.12
    for k, ch in enumerate(chunks):
        start, end = max(0.1, ch[0][1] - 0.02), ch[-1][2] + 0.15
        scene_idx = ch[0][3]
        scene_end = items[scene_idx]["t0"] + items[scene_idx]["dur"]
        hard_stop = scene_end - 0.05
        if k + 1 < len(chunks):  # strictly one group on screen at a time
            hard_stop = min(hard_stop, max(0.1, chunks[k + 1][0][1] - 0.02) - 0.01)
        end = min(end, hard_stop) if k + 1 == len(chunks) or chunks[k + 1][0][3] != scene_idx else hard_stop
        end = max(end, start + 0.12)
        span_parts = []
        key_indices: list[int] = []
        for j, w in enumerate(ch):
            clean = w[0].strip(",;:")
            tex = w[4]
            is_num = bool(re.match(r"^-?\d+(?:\.\d+)?%?$", clean.rstrip(".!?")))
            is_key = bool(tex or is_num)
            if is_key:
                key_indices.append(j)
            k_cls = ' class="cap-key"' if (cap_mode == "learn" and is_key) else ""
            if cap_mode == "learn" and tex:
                # Keep expressive ?/! if meaningful, but drop trailing "." after full math formulas so no lone full stop renders
                raw_trail = clean[len(clean.rstrip(".!?"))] if clean.rstrip(".!?") != clean else ""
                is_formula = any(op in tex for op in ("=", "(", "\\frac", "\\det", "\\sum"))
                trail_punct = "" if (is_formula and raw_trail == ".") else raw_trail
                span_parts.append(f'<span id="c{k}w{j}"{k_cls}><span class="cap-katex" data-latex="{_esc(tex)}">{_esc(clean)}</span>{_esc(trail_punct)}</span>')
            else:
                span_parts.append(f'<span id="c{k}w{j}"{k_cls}>{_esc(clean)}</span>')
        spans = " ".join(span_parts) if cap_mode == "learn" else "".join(span_parts)
        cls = ("cap cap-learn is-punchy" if cap_style == "punchy" else "cap cap-learn") if cap_mode == "learn" else "cap"
        html.append(f'    <div class="{cls}" id="c{k}">{spans}</div>')
        js.append(f'  tl.fromTo("#c{k}", {enter_from}, {{ opacity: 1, y: 0, scale: 1, duration: {enter_dur:.2f}, ease: "{enter_ease}" }}, {start:.3f});')
        fade = min(0.08, max(0.0, end - start - 0.12))
        if fade > 0.02:
            js.append(f'  tl.to("#c{k}", {{ opacity: 0, duration: {fade:.3f}, ease: "power2.in" }}, {end - fade:.3f});')
        js.append(f'  tl.set("#c{k}", {{ opacity: 0, visibility: "hidden" }}, {end:.3f});')
        if cap_mode == "learn":
            hi_col = c.accent if brand.theme == "light" else "#F2C94C"
            base_col = c.ink if brand.theme == "light" else "#F4F7FA"
            for j, w in enumerate(ch):
                t_hi = max(start, w[1])
                js.append(f'  tl.set("#c{k}w{j}", {{ color: "{base_col}" }}, {start:.3f});')
                js.append(f'  tl.set("#c{k}w{j}", {{ color: "{hi_col}" }}, {t_hi:.3f});')
                if j in key_indices:
                    js.append(f'  tl.fromTo("#c{k}w{j}", {{ scale: 1.0 }}, {{ scale: 1.20, duration: 0.11, ease: "power2.out", yoyo: true, repeat: 1 }}, {t_hi:.3f});')
                if j < len(ch) - 1:
                    js.append(f'  tl.set("#c{k}w{j}", {{ color: "{base_col}" }}, {ch[j + 1][1]:.3f});')
        else:
            active_ink = _contrast_ink(c.primary)
            for j, w in enumerate(ch):
                js.append(f'  tl.set("#c{k}w{j}", {{ backgroundColor: "{c.primary}", color: "{active_ink}" }}, {max(start, w[1]):.3f});')
                if j < len(ch) - 1:
                    js.append(f'  tl.set("#c{k}w{j}", {{ backgroundColor: "rgba(0,0,0,0)", color: "{c.ink}" }}, {ch[j + 1][1]:.3f});')
    return "\n".join(html), "\n".join(js)


def _hf_bin() -> str:
    """Local HyperFrames CLI (hyperframes.cmd on Windows)."""
    import os
    name = "hyperframes.cmd" if os.name == "nt" else "hyperframes"
    p = NODE_MODULES / ".bin" / name
    if not p.exists():
        raise FileNotFoundError(f"{p} not found. Run `npm install` in the project folder.")
    return str(p)


def render(built: Built, out_mp4: Path, quality: str = "looks", log=print, progress=None) -> Path:
    hf = _hf_bin()
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd = [str(hf), "render", str(built.project.resolve()), "-o", str(out_mp4.resolve()), "--quality", quality,
           "--fps", str(built.fps)]
    if progress is None:
        cmd.append("--quiet")
    log("[render] " + " ".join(cmd[1:]))
    if progress is None:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=built.project)
        if p.returncode != 0 or not out_mp4.exists():
            raise RuntimeError("HyperFrames render failed:\n" + (p.stderr or p.stdout)[-4000:])
        return out_mp4

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        cwd=built.project,
    )
    tail: list[str] = []
    last_pct = -1
    assert proc.stdout is not None
    for raw_line in proc.stdout:
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("@hf-progress "):
            try:
                data = json.loads(line[len("@hf-progress "):])
                pct = int(data.get("pct", -1))
                if 0 <= pct <= 100 and pct != last_pct:
                    last_pct = pct
                    progress(pct / 100.0)
            except Exception:
                pass
            continue
        m = re.search(r"\b(\d{1,3})%", line)
        if m:
            pct = int(m.group(1))
            if 0 <= pct <= 100 and pct != last_pct:
                last_pct = pct
                progress(pct / 100.0)
        tail.append(line)
        if len(tail) > 80:
            tail = tail[-80:]
        log(f"[render] {line}")
    rc = proc.wait()
    if rc != 0 or not out_mp4.exists():
        raise RuntimeError("HyperFrames render failed:\n" + "\n".join(tail)[-4000:])
    progress(1.0)
    return out_mp4


def check(built: Built) -> dict:
    hf = _hf_bin()
    p = subprocess.run([str(hf), "check", str(built.project.resolve()), "--json", "--samples", "16", "--no-cache"],
                       capture_output=True, text=True, cwd=built.project)
    try:
        return json.loads(p.stdout[p.stdout.find("{"):])
    except Exception:
        return {"raw": (p.stdout + p.stderr)[-3000:]}


def find_headless_chrome() -> str | None:
    for root_dir in (Path.home() / ".cache" / "hyperframes", Path.home() / ".cache" / "puppeteer"):
        if root_dir.exists():
            for name in ("chrome-headless-shell.exe", "chrome.exe", "chrome-headless-shell", "chrome"):
                hits = list(root_dir.rglob(name))
                if hits:
                    return str(hits[0])
    return shutil.which("chrome") or shutil.which("chromium")


def check_learn_bands(built: Built, samples: int = 5) -> dict:
    """Assert Learn cards, 3D subject projected boxes, captions, and HUD stay strictly inside their bands."""
    exe = find_headless_chrome()
    if not exe:
        return {"ok": True, "skipped": True, "reason": "No headless Chrome found"}
    script = """
const pc = require('puppeteer-core'), fs = require('fs'), path = require('path'), http = require('http');
const [exe, rootDir, durStr, nStr] = process.argv.slice(1);
(async () => {
  const root = path.resolve(rootDir);
  const mime = { '.html':'text/html', '.js':'text/javascript', '.css':'text/css', '.woff2':'font/woff2' };
  const srv = http.createServer((req, res) => {
    const cleanUrl = (req.url || '/').split('?')[0];
    const f = path.join(root, cleanUrl === '/' ? 'index.html' : cleanUrl);
    if (!fs.existsSync(f) || !fs.statSync(f).isFile()) { res.statusCode = 404; res.end(); return; }
    res.setHeader('Content-Type', mime[path.extname(f)] || 'application/octet-stream');
    res.end(fs.readFileSync(f));
  });
  await new Promise(r => srv.listen(0, '127.0.0.1', r));
  const b = await pc.launch({ executablePath: exe, headless: true, args: ['--no-sandbox', '--enable-webgl'] });
  const p = await b.newPage();
  await p.setViewport({ width: 1080, height: 1920, deviceScaleFactor: 1 });
  await p.goto('http://127.0.0.1:' + srv.address().port + '/?checkBand=1', { waitUntil: 'networkidle0' });
  await p.waitForFunction(() => window.__ready === true, { timeout: 25000 });
  const dur = Number(durStr), n = Number(nStr);
  const res = await p.evaluate((d, k) => window.__auditLearnBands(d, k), dur, n);
  await b.close(); srv.close();
  console.log(JSON.stringify(res));
})();
"""
    proc = subprocess.run(
        ["node", "-e", script, exe, str(built.project.resolve()), str(built.total), str(samples)],
        capture_output=True, text=True, cwd=ROOT,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Learn band check failed:\n{(proc.stderr or proc.stdout)[-2000:]}")
    return json.loads(proc.stdout.strip().splitlines()[-1])


def _copy_font_family(proj: Path, fam_key: str, fam_name: str, weights=(400, 500, 600, 700, 800)) -> list[dict]:
    pkg = NODE_MODULES / "@fontsource" / fam_key / "files"
    fonts = []
    for wt in weights:
        f = pkg / f"{fam_key}-latin-{wt}-normal.woff2"
        if f.exists():
            shutil.copy(f, proj / "fonts" / f.name)
            fonts.append({"family": fam_name, "src": f"fonts/{f.name}", "weight": wt})
    return fonts


def package_learn_assets(template_ids: list[str], proj: Path, cache_dir: Path, log=print) -> list[str]:
    """Bundle Learn 3D templates (cached by content hash) + copy offline KaTeX CSS/fonts."""
    bundle_srcs = []
    seen = set()
    for tid in template_ids:
        if tid in seen:
            continue
        seen.add(tid)
        dst = proj / "vendor" / f"learn_{tid}.js"
        learn.ensure_learn_bundle(tid, cache_dir, dst, log=log)
        bundle_srcs.append(f"vendor/learn_{tid}.js")
    if seen:
        learn.copy_katex(proj / "katex")
    return bundle_srcs


def build_learn_test(template_id: str, out_dir: Path, duration: float = 9.0, fps: int = 30, log=print, params: dict | None = None) -> Built:
    """Build a headless HyperFrames project from a Cutroom Learn 3D template."""
    W, H = SIZES["portrait"]
    proj = out_dir / "project"
    if proj.exists():
        shutil.rmtree(proj)
    (proj / "vendor").mkdir(parents=True)
    (proj / "fonts").mkdir()
    cache = out_dir.parent / ".cache" if out_dir.parent.name else out_dir / ".cache"
    cache.mkdir(parents=True, exist_ok=True)

    bundles = package_learn_assets([template_id], proj, cache, log=log)
    fonts = _copy_font_family(proj, "ibm-plex-sans", "Body") + _copy_font_family(proj, "ibm-plex-mono", "Mono")

    env = Environment(loader=FileSystemLoader(str(TPL)), autoescape=select_autoescape(["html", "j2"]))
    html = env.get_template("learn_test.html.j2").render(
        W=W,
        H=H,
        fps=fps,
        total=duration,
        template_id=template_id,
        bundle_src=bundles[0],
        fonts=fonts,
        params=params or {},
    )
    (proj / "index.html").write_text(html, encoding="utf-8")
    (proj / "meta.json").write_text(json.dumps({"id": "promo", "name": f"Learn {template_id}"}), encoding="utf-8")
    (proj / "hyperframes.json").write_text(json.dumps({"name": "promo"}), encoding="utf-8")
    # 5 timeline sample points matching poc-frames (0.6s, 3.0s, 4.6s, 6.0s, 8.5s)
    timeline = [{"i": i, "type": "learn", "t0": ts, "dur": 0.0, "narration": ""} for i, ts in enumerate((0.6, 3.0, 4.6, 6.0, 8.5))]
    (out_dir / "timeline.json").write_text(json.dumps({"total": duration, "scenes": timeline}, indent=1), encoding="utf-8")
    return Built(proj, duration, timeline, fps)


def contact_sheet(mp4: Path, timeline: list[dict], out_png: Path, W: int, H: int) -> Path:
    """One frame per scene (at 70% of the scene) tiled into one image, for review."""
    tmp = out_png.parent / ".frames"
    tmp.mkdir(exist_ok=True)
    frames = []
    for sc in timeline:
        ts = sc["t0"] + sc["dur"] * 0.72
        f = tmp / f"f{sc['i']:02d}.png"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{ts:.2f}", "-i", str(mp4), "-frames:v", "1",
                        "-vf", f"scale={360 if H > W else 640}:-2", str(f)], check=True)
        frames.append(f)
    cols = min(len(frames), 5 if H > W else 3)
    ims = [Image.open(f) for f in frames]
    fw, fh = ims[0].size
    rows = math.ceil(len(ims) / cols)
    sheet = Image.new("RGB", (cols * fw + (cols + 1) * 12, rows * fh + (rows + 1) * 12), (30, 30, 36))
    for k, im in enumerate(ims):
        sheet.paste(im, (12 + (k % cols) * (fw + 12), 12 + (k // cols) * (fh + 12)))
    sheet.save(out_png)
    shutil.rmtree(tmp, ignore_errors=True)
    return out_png


def contact_sheet_interval(
    mp4: Path,
    total_dur: float,
    out_png: Path,
    W: int,
    H: int,
    step_sec: float = 2.0,
    start_sec: float = 0.5,
    max_dur: float | None = None,
) -> Path:
    """Sample frames every `step_sec` seconds and tile into one contact sheet."""
    tmp = out_png.parent / f".frames_{out_png.stem}"
    tmp.mkdir(exist_ok=True)
    timestamps: list[float] = []
    limit = min(total_dur - 0.12, max_dur) if max_dur is not None else max(0.6, total_dur - 0.25)
    ts = start_sec
    while ts <= max(start_sec + 0.05, limit):
        timestamps.append(round(ts, 2))
        ts += step_sec
    if not timestamps:
        timestamps = [0.0]
    frames = []
    for idx, t_val in enumerate(timestamps):
        f = tmp / f"t{idx:03d}.png"
        subprocess.run(
            [
                "ffmpeg", "-v", "error", "-y", "-ss", f"{t_val:.2f}", "-i", str(mp4),
                "-frames:v", "1", "-vf", f"scale={300 if H > W else 540}:-2", str(f),
            ],
            check=True,
        )
        if f.exists():
            frames.append(f)
    cols = min(len(frames), 6 if H > W else 4)
    ims = [Image.open(f) for f in frames]
    fw, fh = ims[0].size
    rows = math.ceil(len(ims) / cols)
    sheet = Image.new("RGB", (cols * fw + (cols + 1) * 10, rows * fh + (rows + 1) * 10), (24, 26, 32))
    for k, im in enumerate(ims):
        sheet.paste(im, (10 + (k % cols) * (fw + 10), 10 + (k // cols) * (fh + 10)))
    sheet.save(out_png)
    shutil.rmtree(tmp, ignore_errors=True)
    return out_png


def check_video_frames(mp4: Path, total_dur: float, W: int = 1080, H: int = 1920, step_sec: float = 0.5) -> dict:
    """Sample rendered MP4 every 0.5s and fail if any frame is blank/near-blank outside the HUD."""
    import numpy as np

    tmp = mp4.parent / ".check_frames"
    tmp.mkdir(exist_ok=True)
    blank_frames: list[dict] = []
    sampled = 0
    ts = 0.25
    # Crop strictly above bottom HUD and below top progress pill so chrome cannot disguise an empty canvas
    y_top = int(H * 0.04)
    y_bot = int(H * 0.88)
    try:
        while ts < max(0.3, total_dur - 0.20):
            f = tmp / f"chk_{sampled:03d}.png"
            subprocess.run(
                ["ffmpeg", "-v", "error", "-y", "-ss", f"{ts:.2f}", "-i", str(mp4), "-frames:v", "1", str(f)],
                check=True,
            )
            if f.exists():
                arr = np.asarray(Image.open(f).convert("RGB"), dtype=np.float32)
                body = arr[y_top:y_bot, :, :]
                std_val = float(np.std(body))
                bg_rgb = np.median(body.reshape(-1, 3), axis=0)
                diff = np.max(np.abs(body - bg_rgb), axis=2)
                fg_frac = float(np.mean(diff > 14.0))
                sampled += 1
                if std_val < 3.2 or fg_frac < 0.004:
                    blank_frames.append({"t": round(ts, 2), "std": round(std_val, 3), "fg_frac": round(fg_frac, 5)})
            ts += step_sec
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return {"ok": len(blank_frames) == 0, "sampled": sampled, "blank_frames": blank_frames}


def check_math2d_coverage(mp4: Path, clip_dur: float, min_width_ratio: float = 0.55) -> dict:
    """Sample frames of a math2d clip and assert content bounding box covers >= 55% of frame width and isn't top-clipped."""
    import numpy as np

    tmp = mp4.parent / f".m2d_chk_{mp4.stem}"
    tmp.mkdir(exist_ok=True)
    violations: list[str] = []
    samples: list[dict] = []
    fractions = (0.15, 0.42, 0.68, 0.88)
    try:
        for idx, frac in enumerate(fractions):
            ts = max(0.10, min(clip_dur - 0.12, clip_dur * frac))
            f = tmp / f"s{idx}.png"
            subprocess.run(
                ["ffmpeg", "-v", "error", "-y", "-ss", f"{ts:.2f}", "-i", str(mp4), "-frames:v", "1", str(f)],
                check=True,
            )
            if not f.exists():
                continue
            arr = np.asarray(Image.open(f).convert("RGB"), dtype=np.float32)
            H_px, W_px, _ = arr.shape
            # Estimate background from corner pixels
            corners = np.vstack([arr[4:16, 4:16].reshape(-1, 3), arr[4:16, -16:-4].reshape(-1, 3)])
            bg = np.median(corners, axis=0)
            fg_mask = np.max(np.abs(arr - bg), axis=2) > 16.0
            xs = np.where(np.any(fg_mask, axis=0))[0]
            ys = np.where(np.any(fg_mask, axis=1))[0]
            if len(xs) == 0:
                violations.append(f"t={ts:.2f}s is completely empty")
                samples.append({"t": round(ts, 2), "width_ratio": 0.0, "top_y": None})
                continue
            w_ratio = float(xs[-1] - xs[0] + 1) / float(W_px)
            top_y = int(ys[0])
            samples.append({"t": round(ts, 2), "width_ratio": round(w_ratio, 3), "top_y": top_y})
            if w_ratio < min_width_ratio:
                violations.append(f"t={ts:.2f}s bbox width {w_ratio * 100:.1f}% < {min_width_ratio * 100:.0f}% minimum")
            if top_y <= 2:
                violations.append(f"t={ts:.2f}s content touches/clips top edge (y={top_y}px)")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return {"ok": len(violations) == 0, "violations": violations, "samples": samples}
