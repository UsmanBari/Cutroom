"""Cutroom Learn lesson planner: topic -> verified teaching storyboard + accuracy log."""
from __future__ import annotations

import json
import math
import re
import subprocess
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from . import director, llm, styles
from .learn import manim as learn_manim
from .learn import registry as learn_registry
from .schema import Brand, Storyboard, storyboard_json_schema

ROOT = Path(__file__).resolve().parent.parent
PROMPTS = Path(__file__).resolve().parent / "prompts"
PRECOMPUTE_SCRIPT = Path(__file__).resolve().parent / "learn" / "precompute_audit.mjs"

LEVEL_GUIDANCE = {
    "beginner": (
        "Beginner (~16-year-old): lead with concrete intuition and visual motion before notation. "
        "Keep equations minimal (1-2 simple terms max). Define any technical word in a plain phrase."
    ),
    "intermediate": (
        "Intermediate (senior high / undergrad intro): combine intuitive framing with the governing "
        "equation in KaTeX (`split` + `eqcard` or `math2d`) and define every variable aloud."
    ),
}

_FEW_SHOT_FILES = (
    ROOT / "examples" / "learn" / "gold_big_lr.json",
    ROOT / "examples" / "learn" / "tower_com_demo.json",
    ROOT / "examples" / "learn" / "eigenvector_math2d.json",
)


def _fill(template: str, **kw: Any) -> str:
    for k, v in kw.items():
        template = template.replace("{" + k + "}", str(v))
    return template


def _few_shot_text(topic: str = "") -> str:
    """Few-shot demos; skip any demo that is about the same topic so samples are planned, not copied."""
    stop = {"does", "what", "when", "why", "can", "the", "how", "are", "and", "for", "with", "this", "that"}
    topic_words = {w for w in re.findall(r"[a-z]+", topic.lower()) if len(w) > 2 and w not in stop}
    blocks = []
    for path in _FEW_SHOT_FILES:
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            title_words = {w for w in re.findall(r"[a-z]+", str(data.get("title", "")).lower()) if len(w) > 2 and w not in stop}
            if topic_words and len(topic_words & title_words) >= 2:
                continue
            blocks.append(f"### Example ({path.stem})\n```json\n{json.dumps(data, indent=1)}\n```")
    return "\n\n".join(blocks) if blocks else "(none)"


def _collect_numbers_recursive(obj: Any, prefix: str, out: dict[str, str]) -> None:
    if isinstance(obj, bool):
        return
    if isinstance(obj, (int, float)):
        if math.isfinite(float(obj)):
            for dec in (0, 1, 2, 3):
                cand = f"{abs(float(obj)):.{dec}f}" if dec > 0 else f"{int(round(abs(float(obj))))}"
                c = director._canon_num(cand)
                out.setdefault(c, prefix)
            raw = director._canon_num(f"{abs(float(obj)):g}")
            out.setdefault(raw, prefix)
        return
    if isinstance(obj, list):
        for x in obj:
            _collect_numbers_recursive(x, prefix, out)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            _collect_numbers_recursive(v, f"{prefix}.{k}" if k else prefix, out)


def run_node_precompute(template_id: str, params: dict[str, Any], duration: float = 8.5, fps: int = 30) -> dict[str, Any]:
    """Execute the JS template's real setup+frame precompute step in Node at plan time."""
    tpl_path = learn_registry.TEMPLATES_DIR / f"{template_id}.js"
    if not tpl_path.exists():
        raise FileNotFoundError(f"Learn template JS not found: {tpl_path}")
    cleaned = learn_registry.validate_params(template_id, params)
    proc = subprocess.run(
        ["node", str(PRECOMPUTE_SCRIPT), str(tpl_path), json.dumps(cleaned), f"{duration:.2f}", str(int(fps))],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=45,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout).strip()
        raise RuntimeError(f"Node precompute failed for '{template_id}': {err}")
    lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    return json.loads(lines[-1])


VISUAL_LEARN_TYPES = {"split", "sim3d", "math2d"}
_INLINE_MATH_RE = re.compile(r"\$([^$]+)\$")
_RAW_SYMBOL_RE = re.compile(r"(?<![\\a-zA-Z])(x-bar|y-bar|lambda[_-]?[12]?|sigma[_-]?[12]?|nabla)(?![a-zA-Z])", re.I)

_EST_MIN_DUR = {
    "hook": 1.6, "kinetic": 1.8, "statement": 2.8, "eqcard": 4.2,
    "sim3d": 6.0, "split": 6.5, "math2d": 6.0,
    "pain": 4.2, "stat": 3.6, "brand": 2.6, "screen": 4.6,
    "features": 4.6, "chart": 4.8, "ui": 5.2, "chaos": 4.2, "cta": 4.2, "manim": 5.0,
}


def estimate_lesson_scene_durations(sb: Storyboard) -> list[float]:
    """Estimate per-scene seconds matching composer timing rules."""
    prof = styles.combine(sb.style, sb.intensity)
    eff_speed = sb.speed if sb.speed != 1.05 else 1.17
    eff_wps = 2.65 * eff_speed
    reveal_idx = next((idx_r for idx_r, sc_r in enumerate(sb.scenes) if getattr(sc_r, "is_reveal", False)), None)
    if reveal_idx is None and len(sb.scenes) >= 4:
        reveal_idx = len(sb.scenes) - 2
    durs: list[float] = []
    for i, sc in enumerate(sb.scenes):
        words = len((sc.narration or "").split())
        vo_dur = words / eff_wps if words else 0.0
        lead = 0.08 if i == 0 else (0.50 if (reveal_idx is not None and i == reveal_idx) else 0.12)
        gap = 0.30 if (i == len(sb.scenes) - 1 and getattr(sb, "loop_ending", True)) else 0.11
        base_min = _EST_MIN_DUR.get(sc.type, 3.2)
        if i == 0 and sc.type in ("hook", "kinetic") and (0 < sc.min_duration <= 2.0 or (sc.min_duration == 0 and vo_dur <= 1.3)):
            base_min = min(base_min, 1.5)
        if i == len(sb.scenes) - 1 and sc.type == "statement":
            base_min = min(base_min, 2.8)
        dur_hint = getattr(sc, "duration_hint", 0.0) or (getattr(sc.sim, "duration_hint", 0.0) if sc.type == "split" else 0.0)
        durs.append(max(base_min, float(sc.min_duration or 0.0), float(dur_hint or 0.0), lead + vo_dur + gap))
    return durs


def _status_rule_active(when: str, sigs: dict[str, Any] | None) -> bool:
    if not sigs:
        return True
    w = (when or "").strip().lower()
    for key in ("overshot", "fallen", "broken"):
        if key in w and key in sigs:
            mx = float((sigs[key] or {}).get("max", 0) or 0)
            if "> 0.5" in w or "== 1" in w:
                return mx >= 0.5
            if "<= 0.5" in w or "< 0.5" in w or "== 0" in w:
                return mx < 0.5
    return True


def _scene_text_blob(sc, sigs: dict[str, Any] | None = None) -> str:
    parts = [getattr(sc, "narration", "") or ""]
    d = sc.model_dump() if hasattr(sc, "model_dump") else dict(sc)
    card = d.get("card") if d.get("type") == "split" else (d if d.get("type") == "eqcard" else None)
    for k in ("lines", "items", "title", "label", "headline", "callout", "sub", "tagline", "kicker",
              "steps", "text", "highlight", "labels", "chapter", "hook_text", "overlay_label"):
        v = d.get(k)
        if isinstance(v, str) and v:
            parts.append(v)
        elif isinstance(v, list):
            for x in v:
                parts.append(x.get("title", "") + " " + x.get("text", "") if isinstance(x, dict) else str(x))
    if isinstance(card, dict):
        for k in ("title", "sub"):
            if card.get(k):
                parts.append(str(card[k]))
        for rule in card.get("status", []) or []:
            if rule.get("text") and _status_rule_active(rule.get("when", ""), sigs):
                parts.append(str(rule["text"]))
    return " ".join(str(x) for x in parts if x).lower()


def _norm_math_expr(expr: str) -> str:
    return re.sub(r"\s+", "", str(expr or "")).lower()


def _curvature_bound(expr: str) -> tuple[float, float]:
    """Estimate max Hessian eigenvalue L and GD stability bound 2/L via central finite differences."""
    h = 1e-3
    try:
        f0 = learn_registry.eval_math_func(expr, x=0.0, y=0.0)
        fxx = (learn_registry.eval_math_func(expr, x=h, y=0.0) - 2 * f0 + learn_registry.eval_math_func(expr, x=-h, y=0.0)) / (h * h)
        fyy = (learn_registry.eval_math_func(expr, x=0.0, y=h) - 2 * f0 + learn_registry.eval_math_func(expr, x=0.0, y=-h)) / (h * h)
        fxy = (
            learn_registry.eval_math_func(expr, x=h, y=h)
            - learn_registry.eval_math_func(expr, x=h, y=-h)
            - learn_registry.eval_math_func(expr, x=-h, y=h)
            + learn_registry.eval_math_func(expr, x=-h, y=-h)
        ) / (4 * h * h)
        tr = fxx + fyy
        disc = math.sqrt(max(0.0, (fxx - fyy) ** 2 + 4 * fxy * fxy))
        L = max(1e-6, 0.5 * (tr + disc))
        return float(L), float(2.0 / L)
    except Exception:
        return 2.30, 2.0 / 2.30


def _classify_loss_traj(traj: list[dict[str, Any]]) -> tuple[str, list[float]]:
    losses = [round(float(pt.get("loss", pt.get("f", 0.0))), 4) for pt in traj]
    grows = len(losses) >= 3 and losses[-1] > losses[0] * 1.10 and losses[-1] > losses[-2]
    flips = sum(
        1 for k in range(1, len(traj))
        if (traj[k]["x"] * traj[k - 1]["x"] < -1e-9) or (traj[k]["y"] * traj[k - 1]["y"] < -1e-9)
    )
    regime = "diverges" if grows else ("oscillates" if flips >= 1 else "converges")
    return regime, losses


def verify_lesson_storyboard(
    sb: Storyboard,
    topic: str,
    notes: str,
    brand: Brand,
    target_duration: float,
    *,
    allow_custom: bool = False,
    run_precompute: bool = True,
    check_duration: bool = False,
    check_retention: bool = False,
) -> tuple[list[str], dict[str, Any]]:
    """Run deterministic KaTeX, SymPy, Node-precompute template truth, numeric trace, duration & anti-repeat checks."""
    problems: list[str] = []
    provenance: dict[str, str] = {}
    prev_sims: dict[str, list[dict[str, Any]]] = {}
    prev_maths: dict[str, list[dict[str, Any]]] = {}
    loss_exprs: list[tuple[int, str, str]] = []
    loss_tables: list[dict[str, Any]] = []

    # 1. Source provenance numbers
    for n in director._NUM.findall(topic + "\n" + notes):
        provenance.setdefault(director._canon_num(n), "source:topic/notes")
    for fact in brand.facts:
        for n in director._NUM.findall(fact):
            provenance.setdefault(director._canon_num(n), "source:brand.facts")

    katex_checks: list[dict[str, Any]] = []
    sympy_checks: list[dict[str, Any]] = []
    precompute_traces: list[dict[str, Any]] = []

    def _chk_katex(label: str, tex: str) -> None:
        try:
            learn_registry.validate_katex(tex)
            katex_checks.append({"where": label, "latex": tex, "ok": True})
        except ValueError as exc:
            katex_checks.append({"where": label, "latex": tex, "ok": False, "error": str(exc)})
            problems.append(f"{label} KaTeX compile failed: {exc}")

    def _chk_sympy_single(label: str, tex: str) -> None:
        res = learn_registry.check_equation_steps_sympy([tex])[0]
        res["where"] = label
        sympy_checks.append(res)
        if res["checked"] and res["ok"] is False:
            problems.append(f"{label} SymPy identity check failed: {res['note']}")
        for n in director._NUM.findall(tex):
            provenance.setdefault(director._canon_num(n), f"latex_formula:{label}")

    # 2. Validate templates, KaTeX, SymPy, overlays, and run Node/numpy precompute
    est_durs = estimate_lesson_scene_durations(sb)
    total_est = max(0.1, sum(est_durs))
    non_visual_indices = [i for i, sc in enumerate(sb.scenes) if sc.type not in VISUAL_LEARN_TYPES]
    text_only_dur = sum(est_durs[i] for i in non_visual_indices)
    text_only_pct = text_only_dur / total_est

    if len(non_visual_indices) > 1:
        bad_desc = ", ".join(f"scene {i + 1} ({sb.scenes[i].type})" for i in non_visual_indices)
        problems.append(
            f"Too many text-only scenes ({bad_desc}): at most ONE `statement` or `kinetic` scene is allowed per short "
            "(only as the final takeaway, or as an opening hook <= 2.0s). Every other scene must be `split`, `sim3d`, or `math2d`."
        )
    elif len(non_visual_indices) == 1:
        only_i = non_visual_indices[0]
        only_sc = sb.scenes[only_i]
        is_last = only_i == len(sb.scenes) - 1
        is_short_opener = only_i == 0 and only_sc.type in ("hook", "kinetic") and est_durs[0] <= 2.05
        if not (is_last or is_short_opener):
            problems.append(
                f"Scene {only_i + 1} (`{only_sc.type}`) is a text-only scene in the middle (or > 2.0s opener, ~{est_durs[only_i]:.1f}s). "
                "A text-only scene is allowed ONLY as the final takeaway or as an opening hook <= 2.0s; replace it with `split`, `sim3d`, or `math2d` "
                "and show definitions/questions on top via `hook_text`, `eqcard`, or `overlay_latex`."
            )

    if text_only_pct > 0.25:
        problems.append(
            f"Text-only scenes take {text_only_pct * 100:.1f}% of estimated runtime ({text_only_dur:.1f}s / {total_est:.1f}s), "
            "exceeding the 25.0% maximum. Shorten the closing takeaway narration/min_duration or expand visual `split`/`sim3d`/`math2d` scenes."
        )

    for idx, sc in enumerate(sb.scenes, 1):
        # overlay_latex + inline $...$ KaTeX checks
        if getattr(sc, "overlay_latex", ""):
            _chk_katex(f"scene {idx} overlay_latex", sc.overlay_latex)
            for n in director._NUM.findall(sc.overlay_latex):
                provenance.setdefault(director._canon_num(n), f"latex_formula:scene_{idx}.overlay_latex")

        for inline_field in ("text", "sub", "highlight", "hook_text", "overlay_label"):
            val = getattr(sc, inline_field, "") or ""
            for m_tex in _INLINE_MATH_RE.findall(val):
                _chk_katex(f"scene {idx} {inline_field} inline math", m_tex)
                for n in director._NUM.findall(m_tex):
                    provenance.setdefault(director._canon_num(n), f"latex_formula:scene_{idx}.{inline_field}")

        # Forbid raw spelled-out symbol names ("x-bar", "lambda", etc.) in non-KaTeX display text (e.g. kinetic.text or eqcard.title)
        if sc.type in ("kinetic", "hook"):
            raw_txt = sc.text if sc.type == "kinetic" else " ".join(sc.lines)
            hit_sym = _RAW_SYMBOL_RE.search(_INLINE_MATH_RE.sub("", raw_txt))
            if hit_sym:
                problems.append(
                    f"Scene {idx} shows spelled-out symbol '{hit_sym.group(1)}' as plain words; render math symbols with KaTeX (`$...$`) or on a visual `eqcard`."
                )

        # caption_latex check
        for tok, tex in (getattr(sc, "caption_latex", {}) or {}).items():
            _chk_katex(f"scene {idx} caption_latex[{tok}]", tex)
            for n in director._NUM.findall(tex):
                provenance.setdefault(director._canon_num(n), f"latex_formula:scene_{idx}.caption_latex")

        # eqcard or split.card KaTeX + SymPy
        card = sc if sc.type == "eqcard" else (sc.card if sc.type == "split" and sc.card.type == "eqcard" else None)
        if card is not None:
            _chk_katex(f"scene {idx} eqcard.latex", card.latex)
            _chk_sympy_single(f"scene {idx} eqcard.latex", card.latex)
            for k, sl in enumerate(card.sliders):
                _chk_katex(f"scene {idx} slider[{k}]", sl.label_latex)
                _collect_numbers_recursive([sl.min, sl.max], f"eqcard:{idx}.slider_{sl.signal}", provenance)
            for k, rd in enumerate(card.readouts):
                _chk_katex(f"scene {idx} readout[{k}]", rd.label_latex)
                if rd.signal == "loss":
                    clean_lbl = re.sub(r"\\(?:mathrm|text|mathit)\{([^}]*)\}", r"\1", (rd.label_latex or "")).strip()
                    if clean_lbl == "L":
                        problems.append(
                            f"Symbol clash in scene {idx}: readout[{k}] for signal='loss' uses label_latex='{rd.label_latex}', "
                            "which clashes with Lipschitz curvature L in 2/L. Use '\\\\text{loss}' or 'f' instead."
                        )
                if rd.warn_when:
                    for n in director._NUM.findall(rd.warn_when):
                        provenance.setdefault(director._canon_num(n), f"eqcard:{idx}.warn_when")
            for st_rule in card.status:
                for n in director._NUM.findall(st_rule.when):
                    provenance.setdefault(director._canon_num(n), f"eqcard:{idx}.status_when")

        # sim3d / split.sim precompute truth check
        sim_sc = sc.sim if sc.type == "split" else (sc if sc.type == "sim3d" else None)
        if sim_sc is not None:
            try:
                cleaned = learn_registry.validate_params(sim_sc.template, sim_sc.params)
                _collect_numbers_recursive(cleaned, f"param:{sim_sc.template}", provenance)
                if sim_sc.template == "loss_surface_ball":
                    loss_exprs.append((idx, "loss_surface_ball", _norm_math_expr(str(cleaned.get("expr", "")))))
                if sim_sc.template == "embedding_space":
                    provenance.setdefault("300", "template_meta:embedding_space.glove_dim")
                    provenance.setdefault("69", "template_meta:embedding_space.vocab_size")
                elif sim_sc.template == "bridge_load":
                    provenance.setdefault("6", "template_meta:bridge_load.bays")
                    provenance.setdefault("1", "template_meta:bridge_load.stress_limit")
                elif sim_sc.template == "tower_com":
                    provenance.setdefault("0.5", "template_meta:tower_com.base_edge")

                if run_precompute:
                    est_dur = max(6.5, float(getattr(sim_sc, "duration_hint", 0) or 8.5))
                    trace = run_node_precompute(sim_sc.template, cleaned, duration=est_dur, fps=30)
                    trace["scene"] = idx
                    precompute_traces.append(trace)
                    _collect_numbers_recursive(trace.get("signals"), f"sim_signal:{sim_sc.template}", provenance)
                    _collect_numbers_recursive(trace.get("final_sample"), f"sim_final:{sim_sc.template}", provenance)

                    events_fired = set(trace.get("events_fired", []))
                    sigs = trace.get("signals", {})
                    blob = _scene_text_blob(sc, sigs=sigs)
                    sim_regime = ""

                    # Template-truth assertions
                    if sim_sc.template == "loss_surface_ball":
                        expr_s = str(cleaned.get("expr", ""))
                        eta_v = float(cleaned.get("eta", 0.35))
                        L_val, bound_2L = _curvature_bound(expr_s)
                        traj = trace.get("traj") or []
                        regime, step_losses = _classify_loss_traj(traj) if traj else ("converges", [])
                        sim_regime = regime
                        if step_losses:
                            loss_tables.append({
                                "scene": idx,
                                "template": "loss_surface_ball",
                                "expr": expr_s,
                                "eta": eta_v,
                                "L": round(L_val, 4),
                                "bound_2_over_L": round(bound_2L, 4),
                                "regime": regime,
                                "losses": step_losses,
                            })
                            print(f"[precompute] loss_surface scene={idx} expr={expr_s!r} eta={eta_v} L={L_val:.2f} 2/L={bound_2L:.2f} regime={regime} losses={step_losses}")
                        claims_overshoot = any(w in blob for w in ("overshoot", "diverge", "fly off", "bounces out", "bounces higher", "blow up"))
                        claims_diverge = any(w in blob for w in ("diverge", "climbs higher", "blow up", "bounces higher", "grows every step"))
                        if claims_overshoot and "overshoot" not in events_fired:
                            problems.append(
                                f"Scene {idx} claims the ball overshoots/diverges, but with eta={eta_v} "
                                f"on this loss function (2/L={bound_2L:.2f}), Node precompute showed `overshoot` never fires (losses={step_losses}). "
                                f"Raise `eta` > {bound_2L:.2f} so loss grows, or change card/narration to match (`oscillates` / `converges`)."
                            )
                        elif claims_diverge and step_losses and regime != "diverges":
                            problems.append(
                                f"Scene {idx} claims divergence, but with eta={eta_v} on '{expr_s}' (2/L={bound_2L:.2f}) "
                                f"losses do not grow ({step_losses[0]} -> {step_losses[-1]}, regime='{regime}'). Raise eta > {bound_2L:.2f} or label it '{regime}'."
                            )
                        elif card is not None and card.status and step_losses and regime != "diverges":
                            # Ensure card status doesn't describe active divergence/overshoot when overshot never triggers
                            overshot_max = (sigs.get("overshot") or {}).get("max", 0)
                            if overshot_max < 0.5 and not any("<= 0.5" in r.when or "overshot == 0" in r.when for r in card.status):
                                problems.append(
                                    f"Scene {idx} eqcard status only handles `overshot > 0.5`, which never triggers at eta={eta_v} "
                                    f"(regime='{regime}', losses={step_losses}). Add/use an `overshot <= 0.5` status like 'oscillates cleanly' or raise eta > {bound_2L:.2f}."
                                )
                    elif sim_sc.template == "tower_com":
                        non_q_sents = [s for s in re.split(r"(?<=[.!?])\s+", blob) if not s.strip().endswith("?")]
                        non_q_blob = " ".join(non_q_sents)
                        claims_fall = any(w in non_q_blob for w in ("falls", "fall", "collapse", "collapses", "topple", "topples", "tips over", "crashes")) and not any(
                            neg in non_q_blob for neg in ("doesn't fall", "does not fall", "stays standing", "won't fall", "holds steady", "before it falls")
                        )
                        claims_stable = any(
                            w in non_q_blob
                            for w in (
                                "stays standing", "doesn't fall", "does not fall", "won't fall",
                                "holds steady", "holding steady", "remains upright", "stays safe",
                                "completely safe", "stays balanced", "keeps standing",
                            )
                        ) or (
                            bool(re.search(r"\bstable\b", non_q_blob))
                            and not any(w in non_q_blob for w in ("unstable", "not stable", "falls", "collapse", "collapses", "topple", "tips over", "past the edge"))
                        )
                        fallen_max = float((sigs.get("fallen") or {}).get("max", 0) or 0)
                        wo_max = float((sigs.get("worst_overhang") or {}).get("max", 0) or 0)
                        wl_val = int((sigs.get("worst_level") or {}).get("end", 1) or 1)
                        cx_max = float((sigs.get("com_x") or {}).get("max", 0) or 0)
                        if claims_fall and fallen_max < 0.5:
                            problems.append(
                                f"Scene {idx} claims the tower falls, but with n_blocks={cleaned.get('n_blocks')}, "
                                f"d_max={cleaned.get('d_max')}, Node precompute showed worst_overhang={wo_max:.3f} <= base_edge and `fallen` never triggers."
                            )
                        if fallen_max >= 0.5 and claims_stable:
                            problems.append(
                                f"Scene {idx} states the tower stays stable/standing, but Node Rapier physics shows it FALLS "
                                f"(n_blocks={cleaned.get('n_blocks')}, d_max={cleaned.get('d_max')}, worst_overhang={wo_max:.3f} at level {wl_val}, com_x={cx_max:.3f}, fallen=1)."
                            )
                        if card is not None and run_precompute and check_retention:
                            has_wo_signal = any(rd.signal == "worst_overhang" for rd in card.readouts) or any(
                                "worst_overhang" in r.when for r in card.status
                            )
                            has_fallen_rule = any("fallen" in r.when and ">" in r.when for r in card.status)
                            has_edge_warn = any("worst_overhang" in r.when and ">" in r.when for r in card.status)
                            has_stable_ok = any("worst_overhang" in r.when and "<=" in r.when for r in card.status)
                            if not (has_wo_signal and has_fallen_rule and has_edge_warn and has_stable_ok):
                                problems.append(
                                    f"Scene {idx} tower_com eqcard must monitor `worst_overhang` and use the 3 physics status rules: "
                                    "`fallen > 0.5` ('falling', bad), `worst_overhang > base_edge` ('past the edge, about to tip', warn), "
                                    "and `worst_overhang <= base_edge` ('stable', ok)."
                                )
                            if any("holding steady" in (r.text or "").lower() for r in card.status):
                                problems.append(
                                    f"Scene {idx} status uses 'holding steady'; use 3 states based on `worst_overhang` and `fallen` instead."
                                )
                    elif sim_sc.template == "bridge_load":
                        claims_break = any(w in blob for w in ("snap", "snaps", "break", "breaks", "collapse", "collapses"))
                        broken_max = (sigs.get("broken") or {}).get("max", 0)
                        if claims_break and broken_max < 0.5:
                            problems.append(
                                f"Scene {idx} claims the bridge breaks/collapses, but Node precompute with load_mass={cleaned.get('load_mass')} "
                                f"< break_load={cleaned.get('break_load')} showed `broken` never triggers."
                            )
                        if card is not None and "simplified model" not in (card.title or "").lower():
                            problems.append(
                                f"Scene {idx} uses bridge_load: eqcard title must explicitly say 'simplified model'."
                            )
                    elif sim_sc.template == "embedding_space":
                        actual_nearest = ((sigs.get("nearest") or {}).get("end") or "").lower()
                        if "queen" in blob and actual_nearest and actual_nearest != "queen":
                            problems.append(
                                f"Scene {idx} claims 'queen', but real cosine search returned '{actual_nearest}'."
                            )

                # Anti-duplicate template rule: if the same sim3d template is reused, it MUST show a new regime, outcome, or camera angle.
                outcome_sig = tuple(
                    [1 if float((sigs.get(k) or {}).get("max", 0)) >= 0.5 else 0
                     for k in ("fallen", "overshot", "broken")]
                    + ([sim_regime] if sim_regime else [])
                ) if run_precompute else ()
                cam = sim_sc.camera or ""
                cur_entry = {"scene": idx, "params": cleaned, "camera": cam, "outcome": outcome_sig}
                for prior in prev_sims.get(sim_sc.template, []):
                    same_params = prior["params"] == cleaned
                    same_outcome = bool(outcome_sig) and prior["outcome"] == outcome_sig
                    if same_params and prior["camera"] == cam:
                        problems.append(
                            f"Scene {idx} duplicates '{sim_sc.template}' from scene {prior['scene']} with identical params and camera. "
                            "Vary the parameters (e.g. a stable contrast like d_max=0.14 or safe eta=0.28) and camera angle."
                        )
                    elif sim_sc.template in ("tower_com", "loss_surface_ball", "bridge_load") and same_outcome and prior["camera"] == cam:
                        problems.append(
                            f"Scene {idx} repeats '{sim_sc.template}' with the exact same outcome ({outcome_sig}) and camera as scene {prior['scene']}. "
                            "Show a contrasting regime (e.g. standing vs falling, converging vs overshooting) or a distinct camera angle (`orbit_slow` or `edge_closeup`)."
                        )
                prev_sims.setdefault(sim_sc.template, []).append(cur_entry)
            except Exception as exc:
                problems.append(f"Scene {idx} template check/precompute failed: {exc}")

        # math2d validation + numpy/sympy provenance
        if sc.type == "math2d":
            try:
                if (
                    sc.template == "circle_to_ellipse"
                    and "eigenvector" in (topic or "").lower()
                    and not any(k in (topic + " " + notes).lower() for k in ("singular", "svd"))
                ):
                    problems.append(
                        f"Scene {idx} uses `circle_to_ellipse` (singular values), which is off-topic for an eigenvectors lesson. "
                        "Use a second real-eigenvalue `eigenvectors` matrix or `linear_transform` rotation matrix (`[[0, -1], [1, 0]]`) instead."
                    )
                cleaned_m = learn_registry.validate_manim_params(sc.template, sc.params)
                _collect_numbers_recursive(cleaned_m, f"param:math2d.{sc.template}", provenance)
                summary = learn_manim.compute_template_summary(sc.template, cleaned_m)
                _collect_numbers_recursive(summary, f"numpy:{sc.template}", provenance)
                precompute_traces.append({"scene": idx, "template": sc.template, "kind": "math2d", "summary": summary})
                if sc.template == "gradient_descent_2d":
                    expr_m = str(cleaned_m.get("expr", ""))
                    loss_exprs.append((idx, "gradient_descent_2d", _norm_math_expr(expr_m)))
                    from .learn.manim import gradient_descent_2d as _gd2d
                    gd_res = _gd2d.compute_descent(cleaned_m)
                    reg_m, losses_m = _classify_loss_traj(gd_res["path"])
                    L_m, b_m = _curvature_bound(expr_m)
                    loss_tables.append({
                        "scene": idx,
                        "template": "gradient_descent_2d",
                        "expr": expr_m,
                        "eta": float(cleaned_m.get("lr", 0.3)),
                        "L": round(L_m, 4),
                        "bound_2_over_L": round(b_m, 4),
                        "regime": reg_m,
                        "losses": losses_m,
                    })
                    print(f"[precompute] gradient_descent_2d scene={idx} expr={expr_m!r} eta={cleaned_m.get('lr')} L={L_m:.2f} 2/L={b_m:.2f} regime={reg_m} losses={losses_m}")
                for prior_m in prev_maths.get(sc.template, []):
                    if prior_m["params"] == cleaned_m:
                        problems.append(
                            f"Scene {idx} repeats math2d '{sc.template}' with identical params as scene {prior_m['scene']}; "
                            "use a different matrix/example (e.g. [[3, 1], [0, 2]]) or a different math2d template."
                        )
                prev_maths.setdefault(sc.template, []).append({"scene": idx, "params": cleaned_m})
                if sc.template == "equation_morph":
                    for st in cleaned_m.get("steps", []):
                        _chk_katex(f"scene {idx} equation_morph", st)
                    for sc_res in learn_registry.check_equation_steps_sympy(cleaned_m.get("steps", [])):
                        sc_res["where"] = f"scene {idx} equation_morph"
                        sympy_checks.append(sc_res)
            except Exception as exc:
                problems.append(f"Scene {idx} math2d error: {exc}")

    # 2b. One loss surface function across the whole lesson
    if len({e[2] for e in loss_exprs}) > 1:
        desc = ", ".join(f"scene {s} ({t}): `{expr}`" for s, t, expr in loss_exprs)
        problems.append(
            f"Lesson uses multiple different loss surface functions ({desc}). "
            "Use ONE identical `expr` across every `loss_surface_ball` and `gradient_descent_2d` scene and compare `eta` values on that single surface."
        )

    # 2b-ii. Tower balance lesson must teach the complete sub-stack rule, not incomplete `x-bar <= 0.50` alone
    if check_retention and "tower_com" in prev_sims:
        for idx_tw, sc_tw in enumerate(sb.scenes, 1):
            if sc_tw.type == "statement":
                st_blob = " ".join(str(x) for x in (getattr(sc_tw, "text", ""), getattr(sc_tw, "sub", ""), getattr(sc_tw, "narration", ""))).lower()
                mentions_half = ("0.5" in st_blob) or ("bar{x}" in st_blob) or ("x-bar" in st_blob)
                mentions_sub = any(k in st_blob for k in ("sub-stack", "substack", "sub stack", "upper", "every", "level", "supporting", "worst"))
                if mentions_half and not mentions_sub:
                    problems.append(
                        f"Takeaway scene {idx_tw} claims only `x-bar <= 0.50` without stating that EVERY sub-stack above its supporting block must stay <= 0.50."
                    )

    # 2c. Prompt #12 retention, hook <= 12w, reveal 60-80%, speech cadence, visual pacing checks
    first_nar = (sb.scenes[0].narration or "").strip() if sb.scenes else ""
    first_sent = re.split(r"(?<=[.!?])\s+", first_nar)[0] if first_nar else ""
    hook_word_count = len(first_sent.split())
    reveal_idx = next((idx_r for idx_r, sc_r in enumerate(sb.scenes) if getattr(sc_r, "is_reveal", False)), None)
    if reveal_idx is None and len(sb.scenes) >= 4:
        reveal_idx = len(sb.scenes) - 2
    est_total_tmp = max(1e-6, sum(est_durs))
    reveal_est_pct = round(sum(est_durs[:reveal_idx]) / est_total_tmp * 100.0, 1) if (reveal_idx is not None and reveal_idx > 0) else 0.0

    # Estimated visual change gap check matching composer._collect_visual_events_and_max_gap
    est_vis_events: list[float] = [0.0]
    t_cur = 0.0
    for d_i, sc_i in zip(est_durs, sb.scenes):
        est_vis_events.append(round(t_cur, 2))
        if sc_i.type == "statement":
            est_vis_events.append(round(t_cur + 0.32, 2))
            if getattr(sc_i, "sub", ""):
                est_vis_events.append(round(t_cur + min(1.35, d_i * 0.42), 2))
        elif sc_i.type in VISUAL_LEARN_TYPES:
            stride = 1.8 if sc_i.type == "math2d" else 1.6
            s_t = t_cur + 1.4
            while s_t < t_cur + d_i - 0.3:
                est_vis_events.append(round(s_t, 2))
                s_t += stride
        t_cur += d_i
    est_vis_events.append(round(t_cur, 2))
    est_vis_uniq = sorted(set(est_vis_events))
    est_max_visual_gap = round(max((b - a for a, b in zip(est_vis_uniq, est_vis_uniq[1:])), default=0.0), 2)

    if check_retention:
        if hook_word_count > 12:
            problems.append(
                f"Opening hook sentence has {hook_word_count} words (must be <= 12 words): \"{first_sent}\". Shorten scene 1's opening sentence."
            )
        if reveal_idx is not None and len(sb.scenes) >= 4 and not (60.0 <= reveal_est_pct <= 80.0):
            problems.append(
                f"Main reveal scene ({reveal_idx + 1}) starts at {reveal_est_pct:.1f}% of estimated runtime — "
                "must land at 60%-80% (put contrast examples BEFORE `is_reveal: true`, and only takeaway after). Mark the payoff scene `is_reveal: true`."
            )
        if est_max_visual_gap > 3.5:
            problems.append(
                f"Estimated stretch of {est_max_visual_gap:.1f}s without a visual event (> 3.5s limit). Shorten hold/narration (especially the closing takeaway statement <= 10 words) or add simulation steps/beats."
            )
        for idx_st, sc_st in enumerate(sb.scenes, 1):
            if sc_st.type == "statement":
                st_words = len((sc_st.narration or "").split())
                if st_words > 11:
                    problems.append(
                        f"Closing takeaway scene {idx_st} has {st_words} words; keep closing statement narration to <= 11 words so it stays crisp."
                    )
        if getattr(sb, "hook_type", "question") == "prediction":
            later_blob = " ".join((sc_x.narration or "") for sc_x in sb.scenes[1:]).lower()
            if not any(tok in later_blob for tok in ("answer", "ends up", "falls", "settles", "overshoots", "stays", "converges", "diverges")):
                problems.append("Storyboard uses `hook_type='prediction'`, so later scenes must explicitly reveal the predicted answer.")
        banned = ("thereby", "consequently", "henceforth", "furthermore", "nonetheless", "respectively")
        for idx_s, sc_s in enumerate(sb.scenes, 1):
            low_nar = (sc_s.narration or "").lower()
            hit_b = [bw for bw in banned if re.search(rf"\b{bw}\b", low_nar)]
            if hit_b:
                problems.append(f"Scene {idx_s} narration uses stiff textbook phrasing ({', '.join(hit_b)}). Rewrite conversationally with contractions.")

    # 3. Tight +/-15% duration check when planning to an explicit --duration target
    est_total_runtime = round(sum(est_durs), 2)
    if check_duration and target_duration >= 20.0:
        lo_dur = round(target_duration * 0.85, 1)
        hi_dur = round(target_duration * 1.15, 1)
        if est_total_runtime < lo_dur:
            need_s = target_duration - est_total_runtime
            cur_w = sum(len((s.narration or "").split()) for s in sb.scenes)
            min_w, max_w = _lesson_word_budget(target_duration)
            need_w = max(12, round(need_s * 3.0))
            problems.append(
                f"Estimated video length is {est_total_runtime:.1f}s vs {target_duration:.0f}s target (must be {lo_dur:.1f}s-{hi_dur:.1f}s, +/-15%). "
                f"Currently {cur_w} words; add ~{need_w} more spoken words across visual scenes (target {min_w}-{max_w} words total) or add another visual beat."
            )
        elif est_total_runtime > hi_dur:
            problems.append(
                f"Estimated video length is {est_total_runtime:.1f}s vs {target_duration:.0f}s target (must be <= {hi_dur:.1f}s). Trim redundant words."
            )

    # 4. Director deterministic checks (using grounded numbers from provenance so valid params/signals/numpy pass)
    grounded_source = "\n".join([topic, notes, "Grounded computed values: " + " ".join(sorted(provenance.keys()))])
    dir_probs = director.check(
        sb, brand, grounded_source, target_duration,
        style=sb.style, intensity=sb.intensity, allow_custom=allow_custom,
    )
    problems.extend(dir_probs)

    # 4. Strict per-number provenance trace table across narration + readable on-screen texts
    number_trace: list[dict[str, Any]] = []
    for t in (getattr(sb, "rail", []) or []):
        for n in director._NUM.findall(t):
            cn = director._canon_num(n)
            src = provenance.get(cn)
            number_trace.append({"where": "rail", "raw": n, "canon": cn, "text": t, "status": "traced" if src else "untraced", "source": src})

    for idx, sc in enumerate(sb.scenes, 1):
        for n in director._NUM.findall(sc.narration or ""):
            cn = director._canon_num(n)
            src = provenance.get(cn)
            number_trace.append({
                "where": f"scene_{idx}.narration", "raw": n, "canon": cn,
                "text": sc.narration, "status": "traced" if src else "untraced", "source": src,
            })
        for txt in director._scene_on_screen_texts(sc):
            for n in director._NUM.findall(txt):
                cn = director._canon_num(n)
                src = provenance.get(cn)
                number_trace.append({
                    "where": f"scene_{idx}.on_screen", "raw": n, "canon": cn,
                    "text": txt, "status": "traced" if src else "untraced", "source": src,
                })

    for item in number_trace:
        if item["status"] == "untraced":
            problems.append(
                f"Untraced number '{item['raw']}' in {item['where']} (\"{item['text'][:60]}\") — "
                "must come from notes, template params, precomputed signals, or numpy/sympy."
            )

    # Deduplicate preserving order
    uniq_problems = list(dict.fromkeys(problems))
    log_payload = {
        "topic": topic,
        "notes_chars": len(notes),
        "ok": len(uniq_problems) == 0,
        "problems": uniq_problems,
        "katex_checks": katex_checks,
        "sympy_checks": sympy_checks,
        "precompute_traces": precompute_traces,
        "loss_tables": loss_tables,
        "hook_word_count": hook_word_count,
        "reveal_est_pct": reveal_est_pct,
        "max_visual_gap_est_s": est_max_visual_gap,
        "number_trace": number_trace,
        "text_only_runtime_pct": round(text_only_pct * 100.0, 1),
    }
    return uniq_problems, {
        **log_payload,
        "estimated_runtime_s": est_total_runtime,
    }


def _lesson_word_budget(duration: float) -> tuple[int, int]:
    min_words = max(52, int(duration * 2.75))
    max_words = max(min_words + 18, int(duration * 3.25))
    return min_words, max_words


def _plan_and_score_hooks(
    topic: str,
    notes: str,
    level: str,
    cfg: llm.LLMConfig,
    log=print,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """Generate 3 distinct hook options, score them with the critic (curiosity/clarity/honesty 1..5), and pick best."""
    hook_sys = (
        "You write viral, scientifically honest opening hooks for STEM Shorts.\n"
        "Generate 3 DISTINCT hook options for the topic using different `hook_type` values from:\n"
        "question, wrong_intuition, prediction, stakes, cold_open.\n"
        "Rules: spoken `narration` MUST be <= 12 words, use natural contractions, and NEVER hype or invent false facts; "
        "`hook_text` on screen MUST be <= 6 words.\n"
        'Return ONLY JSON: {"hooks": [{"hook_type": "...", "hook_text": "...", "narration": "..."}]}'
    )
    hook_usr = f"TOPIC: {topic}\nLEVEL: {level}\nNOTES:\n{notes or '(none)'}\nReturn 3 hooks."
    options: list[dict[str, Any]] = []
    try:
        raw = llm.complete(hook_sys, hook_usr, max_tokens=800, config=cfg)
        parsed = llm.extract_json(raw)
        cand = parsed.get("hooks") if isinstance(parsed, dict) else None
        if isinstance(cand, list):
            for h in cand[:3]:
                if isinstance(h, dict) and h.get("narration"):
                    nar = " ".join(str(h["narration"]).split())
                    ht = str(h.get("hook_type", "question")).strip().lower()
                    if ht not in ("question", "wrong_intuition", "prediction", "stakes", "cold_open"):
                        ht = "question"
                    options.append({
                        "hook_type": ht,
                        "hook_text": str(h.get("hook_text", ""))[:60],
                        "narration": nar,
                        "words": len(nar.split()),
                    })
    except Exception:
        pass

    if not options:
        return [], None

    score_sys = (
        "Score each STEM Short hook on curiosity (1-5), clarity (1-5), honesty (1-5).\n"
        "Honesty must be <= 2 if the hook poses an unanswered trick puzzle or exaggerated claim.\n"
        'Return ONLY JSON: {"scores": [{"idx": 0, "curiosity": 4, "clarity": 5, "honesty": 5, "note": "..."}]}'
    )
    try:
        sraw = llm.complete(
            score_sys,
            f"TOPIC: {topic}\nHOOKS:\n{json.dumps(options, indent=1)}",
            max_tokens=700,
            config=cfg,
        )
        sp = llm.extract_json(sraw)
        for row in sp.get("scores", []):
            idx = int(row.get("idx", -1))
            if 0 <= idx < len(options):
                cur = int(row.get("curiosity", 3))
                cla = int(row.get("clarity", 3))
                hon = int(row.get("honesty", 3))
                options[idx]["scores"] = {
                    "curiosity": cur,
                    "clarity": cla,
                    "honesty": hon,
                    "total": cur + cla + hon,
                }
                options[idx]["note"] = str(row.get("note", ""))
    except Exception:
        pass

    for o in options:
        if "scores" not in o:
            w_ok = 5 if o["words"] <= 12 else 2
            o["scores"] = {"curiosity": 4, "clarity": w_ok, "honesty": 4, "total": 8 + w_ok}

    valid = [o for o in options if o["words"] <= 12 and o["scores"]["honesty"] >= 3]
    best = max(valid or options, key=lambda x: x["scores"]["total"])
    for o in options:
        o["selected"] = (o is best)
    log(f"[lesson] 3 hook options scored; winner={best['hook_type']} ({best['scores']['total']}/15): {best['narration']!r}")
    return options, best


def _lesson_system(
    topic: str,
    notes: str,
    level: str,
    duration: float,
    fmt: str,
    intensity: str,
) -> str:
    lvl = level if level in LEVEL_GUIDANCE else "beginner"
    inten = styles.get_intensity(intensity)
    min_words, max_words = _lesson_word_budget(duration)
    tmpl = (PROMPTS / "lesson_director.md").read_text(encoding="utf-8")
    return _fill(
        tmpl,
        duration=int(duration),
        format=fmt,
        level=lvl,
        level_audience="beginner (high school / curious 16-year-old)" if lvl == "beginner" else "intermediate STEM",
        level_guidance=LEVEL_GUIDANCE[lvl],
        min_words=min_words,
        max_words=max_words,
        intensity_id=inten.id,
        sim3d_catalogue=learn_registry.template_catalogue_text(),
        math2d_catalogue=learn_registry.manim_catalogue_text(),
        few_shot_examples=_few_shot_text(topic),
        schema=storyboard_json_schema(),
    )


def generate_lesson(
    topic: str,
    notes: str = "",
    *,
    level: str = "beginner",
    brand: Brand | None = None,
    duration: float = 45.0,
    fmt: str = "portrait",
    intensity: str = "cinematic",
    voice: str = "",
    rounds: int = 5,
    critic: bool = True,
    log=print,
    llm_config=None,
) -> tuple[Storyboard, dict[str, Any]]:
    """Plan a verified Lesson storyboard from topic + optional notes, up to 5 fix rounds."""
    if not topic or not topic.strip():
        raise ValueError("Lesson topic cannot be empty.")
    brand = brand or Brand(name="Cutroom Learn", theme="dark")
    resolved_cfg = llm.resolve_config(llm_config)
    lvl = level if level in LEVEL_GUIDANCE else "beginner"
    inten = styles.get_intensity(intensity)
    allow_custom = "custom" in (topic + " " + notes).lower()

    system = _lesson_system(topic, notes, lvl, duration, fmt, inten.id)
    min_words, max_words = _lesson_word_budget(duration)
    n_scenes_hint = "4 to 5" if duration >= 32 else "3 to 4"
    notes_block = notes.strip() or "(none provided; ground every claim in verified math and chosen template params)"

    hook_options, best_hook = _plan_and_score_hooks(topic, notes, lvl, resolved_cfg, log=log) if critic else ([], None)
    hook_directive = ""
    if best_hook:
        hook_directive = (
            f"\nSELECTED HOOK (`hook_type`: {best_hook['hook_type']!r}):\n"
            f"- Set storyboard `hook_type: {best_hook['hook_type']!r}`\n"
            f"- Scene 1 `hook_text`: {best_hook['hook_text']!r}\n"
            f"- Scene 1 opening sentence (<= 12 words): {best_hook['narration']!r}\n"
        )

    user = (
        f"TOPIC: {topic.strip()}\n"
        f"LEVEL: {lvl}\n"
        f"TARGET DURATION: {int(duration)}s ({fmt}) — plan {n_scenes_hint} scenes totaling {min_words}-{max_words} spoken words.\n"
        "IMPORTANT: Never repeat the exact same failure outcome with the same camera; change parameters (e.g. safe vs unstable) AND set distinct `camera` values (e.g. `pull_back_on_event:release`, `orbit_slow`, `edge_closeup`).\n"
        "Mark the payoff reveal scene (`60%-80%` of runtime) with `is_reveal: true` and provide spoken `emphasis` words per scene."
        f"{hook_directive}\n"
        f"TEACHING NOTES:\n<<<\n{notes_block}\n>>>\n\n"
        "Plan the storyboard JSON."
    )

    feedback = ""
    last_err = ""
    round_history: list[dict[str, Any]] = []
    critic_verdicts: list[dict[str, Any]] = []

    for r in range(1, rounds + 1):
        log(f"[lesson] draft {r} ({resolved_cfg.provider}/{resolved_cfg.model})")
        reply = llm.complete(system, user + feedback, max_tokens=4096, config=resolved_cfg)
        try:
            sb = Storyboard.model_validate(llm.extract_json(reply))
        except (ValidationError, llm.LLMError) as exc:
            last_err = str(exc)
            round_history.append({"round": r, "stage": "schema", "problems": [last_err[:500]]})
            feedback = f"\n\nYour last JSON was invalid:\n{last_err[:3000]}\nReturn corrected valid JSON only."
            continue

        sb.format = fmt  # type: ignore[assignment]
        sb.style = "clear"
        sb.intensity = inten.id
        if voice:
            sb.voice = voice
        if best_hook and not sb.hook_type:
            sb.hook_type = best_hook["hook_type"]
        if sb.captions is False:
            sb.captions = "learn"

        # Strict Prompt 12 retention checks only when planning a >= 32s full short with critic enabled
        use_ret = bool(critic and duration >= 30.0)
        problems, audit_log = verify_lesson_storyboard(
            sb, topic, notes, brand, duration, allow_custom=allow_custom, run_precompute=True,
            check_duration=True, check_retention=use_ret,
        )

        if critic and not problems:
            log("[lesson] teaching critic review")
            critic_sys = _fill((PROMPTS / "lesson_critic.md").read_text(encoding="utf-8"), level=lvl, duration=int(duration))
            crit_reply = llm.complete(
                critic_sys,
                f"TOPIC: {topic}\nLEVEL: {lvl}\nNOTES:\n{notes_block}\n\n"
                f"PRECOMPUTE VERIFICATION:\n{json.dumps(audit_log['precompute_traces'], indent=1)}\n\n"
                f"STORYBOARD:\n{sb.model_dump_json(indent=1)}",
                max_tokens=2000,
                config=resolved_cfg,
            )
            try:
                verdict = llm.extract_json(crit_reply)
                critic_verdicts.append({"round": r, **verdict})
                if not verdict.get("ok", True):
                    problems = [str(p) for p in verdict.get("problems", [])][:6]
            except llm.LLMError:
                pass

        round_history.append({"round": r, "ok": len(problems) == 0, "problems": problems})
        if not problems:
            audit_log.update({
                "level": lvl,
                "duration": duration,
                "format": fmt,
                "provider": resolved_cfg.provider,
                "model": resolved_cfg.model,
                "rounds_used": r,
                "round_history": round_history,
                "critic_verdicts": critic_verdicts,
                "hook_type": getattr(sb, "hook_type", "question"),
                "hook_options": hook_options,
            })
            return sb, audit_log

        last_err = "; ".join(problems)
        log("[lesson] fixing: " + last_err[:280])
        feedback = (
            "\n\nHere is your previous storyboard:\n"
            + sb.model_dump_json(indent=1)
            + "\n\nFix these exact problems and return the full corrected JSON only:\n- "
            + "\n- ".join(problems)
        )

    raise llm.LLMError(f"Lesson planner could not produce a verified storyboard after {rounds} rounds: {last_err}")
