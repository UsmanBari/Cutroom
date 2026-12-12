"""Director agent: content -> optional copy rewrite -> validated Storyboard.

Loop: copy rewrite (for clear/witty/story) -> draft -> schema validation
-> deterministic checks (facts, assets, length, verbatim for as_written)
-> LLM claim check -> LLM critic -> revise. Up to `rounds` passes; only a
storyboard that passes all checks is returned.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from pydantic import ValidationError

from . import llm, styles
from .learn import registry as learn_registry
from .schema import Brand, Storyboard, storyboard_json_schema

PROMPTS = Path(__file__).parent / "prompts"
WORDS_PER_SEC = 2.6


def _fill(template: str, **kw) -> str:
    for k, v in kw.items():
        template = template.replace("{" + k + "}", str(v))
    return template


def _scene_on_screen_texts(scene) -> list[str]:
    d = scene.model_dump() if hasattr(scene, "model_dump") else dict(scene)
    out: list[str] = []
    for k in ("lines", "items", "title", "label", "headline", "callout", "sub", "tagline", "kicker",
              "steps", "text", "highlight", "labels", "chapter", "hook_text", "overlay_label"):
        v = d.get(k)
        if isinstance(v, str) and v:
            out.append(v)
        elif isinstance(v, list):
            for x in v:
                out.append(x["title"] + " " + x.get("text", "") if isinstance(x, dict) else str(x))
    if d.get("type") == "stat":
        out.append(f'{d["prefix"]}{d["value"]}{d["suffix"]}')
    elif d.get("type") == "chart":
        out += [str(v) for v in d["values"]]
    elif d.get("type") == "ui":
        for comp in d.get("components", []):
            ck = comp.get("kind")
            for f in ("title", "tag", "status", "label", "value", "flag", "sub", "active_tag"):
                if comp.get(f):
                    out.append(str(comp[f]))
            for ln in comp.get("lines", []):
                out.append(str(ln))
            for r in comp.get("rows", []):
                out.append(f"{r.get('label', '')} {r.get('value', '')} {r.get('badge', '')}")
            for m in comp.get("messages", []):
                out.append(f"{m.get('tag', '')} {m.get('text', '')}")
            for ft in comp.get("floating_tags", []):
                out.append(str(ft))
            for ch in comp.get("chips", []):
                out.append(f"{ch.get('label', '')} {ch.get('value', '')}")
            for tg in comp.get("tags", []):
                out.append(str(tg))
    elif d.get("type") == "eqcard":
        for rule in d.get("status", []):
            if rule.get("text"):
                out.append(str(rule["text"]))
    elif d.get("type") == "split":
        if isinstance(d.get("card"), dict):
            out.extend(_scene_on_screen_texts(d["card"]))
    return out


def _on_screen_texts(sb: Storyboard) -> list[str]:
    out = list(getattr(sb, "rail", []) or [])
    for s in sb.scenes:
        out.extend(_scene_on_screen_texts(s))
    return out


_NUM = re.compile(r"\d+(?:[.,]\d+)?")
_WORD = re.compile(r"[a-z0-9]+(?:'[a-z0-9]+)?")


def _norm_text(text: str) -> str:
    cleaned = (
        text.replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2014", "-")
        .replace("\u2013", "-")
    )
    return " ".join(cleaned.split()).lower()


def _check_learn_scene(idx: int, s, problems: list[str]) -> None:
    if getattr(s, "overlay_latex", ""):
        try:
            learn_registry.validate_katex(s.overlay_latex)
        except ValueError as exc:
            problems.append(f"Scene {idx} overlay_latex error: {exc}")
    if s.type == "sim3d":
        try:
            manifest = learn_registry.get_template(s.template)
        except KeyError as exc:
            problems.append(f"Scene {idx}: {exc}")
            return
        try:
            learn_registry.validate_params(s.template, s.params)
        except ValueError as exc:
            problems.append(f"Scene {idx}: {exc}")
        if s.camera and s.camera not in manifest.get("camera", []):
            problems.append(f"Scene {idx}: unknown camera rig '{s.camera}' for '{s.template}'.")
        for ev in s.sync:
            if ev not in manifest.get("events", []):
                problems.append(f"Scene {idx}: unknown event '{ev}' in sync for '{s.template}'.")
    elif s.type == "eqcard":
        _check_eqcard(idx, s, None, problems)
    elif s.type == "math2d":
        try:
            manifest = learn_registry.get_manim_template(s.template)
        except KeyError as exc:
            problems.append(f"Scene {idx}: {exc}")
            return
        try:
            learn_registry.validate_manim_params(s.template, s.params)
        except ValueError as exc:
            problems.append(f"Scene {idx}: {exc}")
        for beat in s.sync:
            if beat not in manifest.get("beats", []):
                problems.append(f"Scene {idx}: unknown beat '{beat}' in sync for math2d '{s.template}'.")
    elif s.type == "split":
        _check_learn_scene(idx, s.sim, problems)
        try:
            manifest = learn_registry.get_template(s.sim.template)
        except KeyError:
            manifest = None
        if s.card.type == "eqcard":
            _check_eqcard(idx, s.card, manifest, problems)


def _check_eqcard(idx: int, card, manifest: dict | None, problems: list[str]) -> None:
    try:
        learn_registry.validate_katex(card.latex)
        for sl in card.sliders:
            learn_registry.validate_katex(sl.label_latex)
        for rd in card.readouts:
            learn_registry.validate_katex(rd.label_latex)
    except ValueError as exc:
        problems.append(f"Scene {idx} eqcard LaTeX error: {exc}")
    allowed_sigs = set(manifest["signals"]) if manifest else None
    for sl in card.sliders:
        if allowed_sigs is not None and sl.signal not in allowed_sigs:
            problems.append(f"Scene {idx}: slider signal '{sl.signal}' does not exist in template '{manifest['id']}'.")
    for rd in card.readouts:
        if allowed_sigs is not None and rd.signal not in allowed_sigs:
            problems.append(f"Scene {idx}: readout signal '{rd.signal}' does not exist in template '{manifest['id']}'.")
        if rd.warn_when:
            try:
                learn_registry.validate_expr(rd.warn_when, allowed_vars=allowed_sigs)
            except learn_registry.SafeExprError as exc:
                problems.append(f"Scene {idx} warn_when invalid: {exc}")
    for rule in card.status:
        try:
            learn_registry.validate_expr(rule.when, allowed_vars=allowed_sigs)
        except learn_registry.SafeExprError as exc:
            problems.append(f"Scene {idx} status expression invalid: {exc}")


def _check_verbatim(sb: Storyboard, source: str) -> list[str]:
    """Ensure every narration line in as_written mode is verbatim from source."""
    problems: list[str] = []
    src_norm = _norm_text(source)
    src_words = set(_WORD.findall(src_norm))

    for idx, s in enumerate(sb.scenes, 1):
        if not s.narration.strip():
            continue
        nar_norm = _norm_text(s.narration)
        extra_words = [w for w in _WORD.findall(nar_norm) if w not in src_words]
        if extra_words:
            problems.append(
                f'Scene {idx} narration contains words not in source ({", ".join(extra_words[:6])}). '
                "Use exact wording from the source."
            )
            continue
        sentences = [seg.strip() for seg in re.split(r"(?<=[.!?])\s+", nar_norm) if seg.strip()]
        if not sentences:
            sentences = [nar_norm]
        for seg in sentences:
            seg_bare = seg.rstrip(".!?,;:")
            if seg not in src_norm and seg_bare not in src_norm:
                problems.append(
                    f'Scene {idx} narration "{s.narration[:70]}" is not a verbatim substring of the source. '
                    "Keep the user's exact words and only split across scenes."
                )
                break
    return problems


def _canon_num(raw: str) -> str:
    s = raw.replace(",", "")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s


def check(sb: Storyboard, brand: Brand, source: str, duration: float, style: str = styles.DEFAULT_STYLE,
          intensity: str = styles.DEFAULT_INTENSITY, allow_custom: bool = False) -> list[str]:
    """Deterministic checks that an LLM cannot be trusted to do alone."""
    problems: list[str] = []
    inten = styles.get_intensity(intensity)
    allowed = source + "\n" + "\n".join(brand.facts)
    norm_allowed = {_canon_num(n) for n in _NUM.findall(allowed)}

    for t in (getattr(sb, "rail", []) or []):
        for n in _NUM.findall(t):
            if _canon_num(n) not in norm_allowed:
                problems.append(f'Number "{n}" in rail "{t[:40]}" is not in the source content.')

    for idx, s in enumerate(sb.scenes, 1):
        # Narration is ALWAYS strictly checked for invented numbers regardless of illustrative flag.
        for n in _NUM.findall(s.narration):
            if _canon_num(n) not in norm_allowed:
                problems.append(f'Number "{n}" in scene {idx} narration "{s.narration[:60]}" is not in the source content. Remove it or use a real one.')
        is_illus = bool(getattr(s, "illustrative", False)) and s.type in ("ui", "chaos")
        sample_nums = (
            {_canon_num(n) for sv in getattr(s, "sample_values", []) for n in _NUM.findall(str(sv))}
            if is_illus else set()
        )
        scene_allowed = norm_allowed | sample_nums
        for t in _scene_on_screen_texts(s):
            for n in _NUM.findall(t):
                if _canon_num(n) not in scene_allowed:
                    hint = " or set illustrative=true and list it in sample_values" if s.type in ("ui", "chaos") else ""
                    problems.append(f'Number "{n}" in scene {idx} ({s.type}) "{t[:50]}" is not in the source content{hint}.')

        if s.type == "screen" and s.asset not in brand.screens and not (brand.root / "screens" / s.asset).exists():
            problems.append(f'Screen asset "{s.asset}" does not exist. Use one of: {", ".join(brand.screens)}')
        if s.type == "manim" and s.template == "custom" and not allow_custom:
            problems.append(f"Scene {idx}: manim template 'custom' is restricted unless explicitly requested; use 'math2d' or 'manim' template='flow'.")
        if s.type == "hook" and sum(len(l.split()) for l in s.lines) > 10:
            problems.append("Hook is too wordy: max ~10 words on screen.")
        if s.type == "kinetic":
            kwords = s.text.split()
            if len(kwords) > 3:
                problems.append(f'Kinetic text "{s.text}" is too long: max 3 words.')
            if any(len(w) > 16 for w in kwords):
                problems.append(f'Kinetic word in "{s.text}" is too wide and may overlap or clip.')
            if s.effect not in inten.kinetic_effects:
                problems.append(f'{inten.id} intensity does not allow kinetic effect "{s.effect}". Use: {", ".join(inten.kinetic_effects)}.')
        if s.type == "chaos":
            if len(s.labels) > 8:
                problems.append(f"Chaos scene {idx} has {len(s.labels)} labels; max 8.")
            if any(len(lb.split()) > 4 for lb in s.labels):
                problems.append(f"Chaos label in scene {idx} exceeds 4 words; keep labels concise.")
        if s.type == "ui":
            n_comp = len(s.components)
            if n_comp > 4:
                problems.append(f"UI scene {idx} has {n_comp} components; max 4.")
            if s.active is not None and not (0 <= s.active < n_comp):
                problems.append(f"UI scene {idx} active index {s.active} is out of bounds.")
            for a, b in s.connections:
                if not (0 <= a < n_comp and 0 <= b < n_comp and a != b):
                    problems.append(f"UI scene {idx} connection ({a}, {b}) is invalid.")
        for field in ("headline", "title"):
            v = getattr(s, field, None)
            if isinstance(v, str) and v and len(v.split()) > 9:
                problems.append(f'{s.type} {field} "{v}" is too long; max ~7 words.')
        _check_learn_scene(idx, s, problems)
    types = [s.type for s in sb.scenes]
    has_learn = any(t in ("sim3d", "eqcard", "split", "math2d") for t in types)
    wps = 2.95 if has_learn else WORDS_PER_SEC
    scene_pad = 0.35 if has_learn else 0.9
    words = sum(len(s.narration.split()) for s in sb.scenes)
    est = words / wps + scene_pad * len(sb.scenes)
    target_min_words = max(15, round((duration * 0.68 - scene_pad * len(sb.scenes)) * wps))
    target_max_words = max(target_min_words + 15, round((duration * 1.15 - scene_pad * len(sb.scenes)) * wps))
    if est > duration * 1.25:
        problems.append(
            f"Narration is too long: currently {words} words (~{est:.0f}s vs {duration:.0f}s target). "
            f"Trim to roughly {target_min_words}-{target_max_words} total words across all scenes."
        )
    if est < duration * 0.6:
        problems.append(
            f"Narration is too short: currently {words} words (~{est:.0f}s vs {duration:.0f}s target). "
            f"Expand to roughly {target_min_words}-{target_max_words} total words across all scenes."
        )
    allowed_openers = ("hook", "kinetic", "ui", "split", "sim3d", "eqcard", "math2d") if (inten.id == "cinematic" or has_learn) else ("hook", "kinetic")
    if types[0] not in allowed_openers:
        problems.append(f"First scene must be one of: {', '.join(allowed_openers)}.")
    for a, b in zip(types, types[1:]):
        # Visual-first Learn shorts chain split/sim3d/math2d on purpose (no text cards between them).
        if a == b and a not in ("screen", "ui", "kinetic", "split", "sim3d", "math2d"):
            problems.append(f"Two '{a}' scenes in a row; vary the rhythm.")
    if inten.id == "calm" and sb.chapter_hud:
        problems.append("Calm intensity must keep chapter_hud false.")
    if style == "as_written":
        problems.extend(_check_verbatim(sb, source))
    return problems


def rewrite_copy(source: str, brand: Brand, profile: styles.StyleProfile, duration: float,
                 llm_config=None) -> str:
    """Turn source notes into a style-aligned copy brief (hook, tagline, narration beats)."""
    target_words = max(25, int((duration - 5) * WORDS_PER_SEC))
    system = _fill(
        profile.prompt_text(),
        brand_name=brand.name,
        duration=int(duration),
        target_words=target_words,
        tone=brand.tone,
        audience=brand.audience or "general",
    )
    facts = "\n".join(f"- {f}" for f in brand.facts) or "- (none)"
    user = f"SOURCE CONTENT:\n<<<\n{source}\n>>>\n\nAPPROVED FACTS:\n{facts}\n\nWrite the copy brief JSON."
    reply = llm.complete(system, user, max_tokens=2500, config=llm_config)
    try:
        brief = llm.extract_json(reply)
        lines = [
            f"STYLE: {profile.id} ({profile.label})",
            f"HOOK LINES: {json.dumps(brief.get('hook', []))}",
            f"TAGLINE: {brief.get('tagline', '')}",
            "BEATS:",
        ]
        for b in brief.get("beats", []):
            lines.append(f"- [{b.get('role', 'beat')}] screen: {b.get('on_screen', '')} | voice: {b.get('narration', '')}")
        return "\n".join(lines)
    except llm.LLMError:
        return reply.strip()


def claim_check(sb: Storyboard, brand: Brand, source: str, style: str = styles.DEFAULT_STYLE,
                llm_config=None) -> list[str]:
    """Ask the LLM to flag any factual claim not supported by source/facts."""
    system = _fill((PROMPTS / "claims.md").read_text(encoding="utf-8"), style_id=style)
    reply = llm.complete(
        system,
        f"STYLE: {style}\nSOURCE:\n{source}\n\nAPPROVED FACTS:\n" + "\n".join(brand.facts)
        + f"\n\nSTORYBOARD:\n{sb.model_dump_json(indent=1)}",
        max_tokens=2000,
        config=llm_config,
    )
    try:
        verdict = llm.extract_json(reply)
    except llm.LLMError:
        return []
    raw = verdict.get("unsupported") or verdict.get("claims") or verdict.get("problems") or []
    return [
        str(c) if str(c).lower().startswith("unsupported") else f"Unsupported claim: {c}"
        for c in raw
        if str(c).strip()
    ]


def _style_guidance(profile: styles.StyleProfile) -> str:
    return "\n".join([
        f"- Narration rules: {profile.words_per_scene}",
        f"- Hook rules: {profile.hook_rules}",
        f"- Preferred scene mix: {profile.preferred_mix}",
        f"- Preferred scene order: {profile.preferred_order}",
        f"- Default transition: {profile.default_transition}",
        "",
        profile.prompt_text().strip(),
    ])


def _intensity_guidance(profile: styles.StyleProfile, inten: styles.IntensityProfile) -> str:
    lines = [f"- {inten.planner_note}"]
    if inten.id == "cinematic" or profile.id == "story":
        lines.append(
            "- Narrative arc: structure the video as a short argument — "
            "problem / failure moment -> claim -> proof or product reveal -> closing question (`statement`) or `cta`."
        )
    if inten.hud_default:
        lines.append("- Set `chapter_hud: true`, supply concise `chapter` labels on scenes (grouping 1-3 scenes per chapter), and set `rail` (2-4 short milestone markers).")
    return "\n".join(lines)


def _system(brand: Brand, duration: float, fmt: str, profile: styles.StyleProfile,
            inten: styles.IntensityProfile | None = None) -> str:
    inten = inten or styles.get_intensity(None)
    tmpl = (PROMPTS / "director.md").read_text(encoding="utf-8")
    return _fill(
        tmpl,
        duration=int(duration), format=fmt, brand_name=brand.name, url=brand.url, tone=brand.tone,
        audience=brand.audience or "general",
        facts="\n".join(f"- {f}" for f in brand.facts) or "- (none)",
        screens="\n".join(f"- {k}: {v}" for k, v in brand.screens.items()) or "- (none)",
        style_id=profile.id,
        style_guidance=_style_guidance(profile),
        intensity_id=inten.id,
        intensity_guidance=_intensity_guidance(profile, inten),
        learn_catalogue=learn_registry.template_catalogue_text(),
        manim_catalogue=learn_registry.manim_catalogue_text(),
        schema=storyboard_json_schema(),
    )


def generate(source: str, brand: Brand, duration: float = 35, fmt: str = "portrait",
             style: str = styles.DEFAULT_STYLE, rounds: int = 3, critic: bool = True,
             log=print, llm_config=None, intensity: str = styles.DEFAULT_INTENSITY) -> Storyboard:
    profile = styles.get_style(style)
    inten = styles.get_intensity(intensity)
    system = _system(brand, duration, fmt, profile, inten)

    brief_block = ""
    if profile.rewrite:
        log(f"[director] rewrite ({profile.id})")
        brief = rewrite_copy(source, brand, profile, duration, llm_config=llm_config)
        brief_block = f"\n\nCOPY BRIEF ({profile.id} style — use this hook, tagline and voice):\n<<<\n{brief}\n>>>"

    user = f"SOURCE CONTENT:\n<<<\n{source}\n>>>{brief_block}\n\nWrite the storyboard JSON."
    feedback = ""
    last_err = ""
    for r in range(1, rounds + 1):
        log(f"[director] draft {r}")
        reply = llm.complete(system, user + feedback, config=llm_config)
        try:
            sb = Storyboard.model_validate(llm.extract_json(reply))
        except (ValidationError, llm.LLMError) as e:
            last_err = str(e)
            feedback = f"\n\nYour last JSON was invalid:\n{last_err[:3000]}\nReturn corrected JSON only."
            continue
        sb.format = fmt  # type: ignore[assignment]
        sb.style = profile.id
        sb.intensity = inten.id
        problems = check(sb, brand, source, duration, style=profile.id, intensity=inten.id,
                         allow_custom=("custom" in source.lower()))
        if not problems:
            log("[director] claim check")
            problems = claim_check(sb, brand, source, style=profile.id, llm_config=llm_config)
        if critic and not problems:
            log("[director] critic review")
            crit = llm.complete(
                (PROMPTS / "critic.md").read_text(encoding="utf-8"),
                f"TARGET: {duration}s {fmt} | STYLE: {profile.id} | INTENSITY: {inten.id}\nSOURCE:\n{source}\n\nAPPROVED FACTS:\n" + "\n".join(brand.facts)
                + f"\n\nSCREENS:\n{json.dumps(brand.screens, indent=1)}\n\nSTORYBOARD:\n{sb.model_dump_json(indent=1)}",
                max_tokens=2000,
                config=llm_config,
            )
            try:
                verdict = llm.extract_json(crit)
                if not verdict.get("ok", True):
                    problems = [str(p) for p in verdict.get("problems", [])][:8]
            except llm.LLMError:
                pass
        if not problems:
            return sb
        last_err = "; ".join(problems)
        log("[director] fixing: " + last_err[:300])
        feedback = ("\n\nHere is your previous storyboard:\n" + sb.model_dump_json(indent=1)
                    + "\n\nFix these problems and return the full corrected JSON only:\n- " + "\n- ".join(problems))
    raise llm.LLMError(f"Director could not produce a clean storyboard: {last_err}")
