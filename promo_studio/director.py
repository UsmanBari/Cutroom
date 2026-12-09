"""Director agent: content -> validated Storyboard.

Loop: draft -> schema validation -> deterministic checks (facts, assets, length)
-> LLM critic -> revise. Up to `rounds` passes; only a storyboard that passes
the checks is returned.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from pydantic import ValidationError

from . import llm
from .schema import Brand, Storyboard, storyboard_json_schema

PROMPTS = Path(__file__).parent / "prompts"
WORDS_PER_SEC = 2.6


def _fill(template: str, **kw) -> str:
    for k, v in kw.items():
        template = template.replace("{" + k + "}", str(v))
    return template


def _on_screen_texts(sb: Storyboard) -> list[str]:
    out = []
    for s in sb.scenes:
        d = s.model_dump()
        for k in ("lines", "items", "title", "label", "headline", "callout", "sub", "tagline", "kicker", "steps"):
            v = d.get(k)
            if isinstance(v, str):
                out.append(v)
            elif isinstance(v, list):
                for x in v:
                    out.append(x["title"] + " " + x.get("text", "") if isinstance(x, dict) else str(x))
        if d.get("type") in ("stat",):
            out.append(f'{d["prefix"]}{d["value"]}{d["suffix"]}')
        if d.get("type") == "chart":
            out += [str(v) for v in d["values"]]
    return out


_NUM = re.compile(r"\d+(?:[.,]\d+)?")


def check(sb: Storyboard, brand: Brand, source: str, duration: float) -> list[str]:
    """Deterministic checks that an LLM cannot be trusted to do alone."""
    problems: list[str] = []
    allowed = source + "\n" + "\n".join(brand.facts)
    allowed_nums = {n.replace(",", "") for n in _NUM.findall(allowed)}
    for t in _on_screen_texts(sb) + [s.narration for s in sb.scenes]:
        for n in _NUM.findall(t):
            n2 = n.replace(",", "")
            if n2.rstrip("0").rstrip(".") not in {a.rstrip("0").rstrip(".") for a in allowed_nums}:
                problems.append(f'Number "{n}" in "{t[:60]}" is not in the source content. Remove it or use a real one.')
    for s in sb.scenes:
        if s.type == "screen" and s.asset not in brand.screens and not (brand.root / "screens" / s.asset).exists():
            problems.append(f'Screen asset "{s.asset}" does not exist. Use one of: {", ".join(brand.screens)}')
        if s.type == "hook" and sum(len(l.split()) for l in s.lines) > 10:
            problems.append("Hook is too wordy: max ~10 words on screen.")
        for field in ("headline", "title"):
            v = getattr(s, field, None)
            if isinstance(v, str) and len(v.split()) > 9:
                problems.append(f'{s.type} {field} "{v}" is too long for a phone; max ~7 words.')
    words = sum(len(s.narration.split()) for s in sb.scenes)
    est = words / WORDS_PER_SEC + 0.9 * len(sb.scenes)
    if est > duration * 1.25:
        problems.append(f"Narration is too long: ~{est:.0f}s estimated vs {duration:.0f}s target. Cut words.")
    if est < duration * 0.6:
        problems.append(f"Narration is too short: ~{est:.0f}s estimated vs {duration:.0f}s target.")
    types = [s.type for s in sb.scenes]
    if types[0] != "hook":
        problems.append("First scene must be a hook.")
    for a, b in zip(types, types[1:]):
        if a == b and a != "screen":
            problems.append(f"Two '{a}' scenes in a row; vary the rhythm.")
    return problems


def _system(brand: Brand, duration: float, fmt: str) -> str:
    tmpl = (PROMPTS / "director.md").read_text(encoding="utf-8")
    return _fill(
        tmpl,
        duration=int(duration), format=fmt, brand_name=brand.name, url=brand.url, tone=brand.tone,
        audience=brand.audience or "general",
        facts="\n".join(f"- {f}" for f in brand.facts) or "- (none)",
        screens="\n".join(f"- {k}: {v}" for k, v in brand.screens.items()) or "- (none)",
        schema=storyboard_json_schema(),
    )


def claim_check(sb: Storyboard, brand: Brand, source: str) -> list[str]:
    """Ask the LLM to flag any on-screen line or narration sentence not supported by source/facts."""
    reply = llm.complete(
        (PROMPTS / "claims.md").read_text(encoding="utf-8"),
        f"SOURCE:\n{source}\n\nAPPROVED FACTS:\n" + "\n".join(brand.facts)
        + f"\n\nSTORYBOARD:\n{sb.model_dump_json(indent=1)}",
        max_tokens=2000,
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


def generate(source: str, brand: Brand, duration: float = 35, fmt: str = "portrait",
             rounds: int = 3, critic: bool = True, log=print) -> Storyboard:
    system = _system(brand, duration, fmt)
    user = f"SOURCE CONTENT:\n<<<\n{source}\n>>>\n\nWrite the storyboard JSON."
    feedback = ""
    last_err = ""
    for r in range(1, rounds + 1):
        log(f"[director] draft {r}")
        reply = llm.complete(system, user + feedback)
        try:
            sb = Storyboard.model_validate(llm.extract_json(reply))
        except (ValidationError, llm.LLMError) as e:
            last_err = str(e)
            feedback = f"\n\nYour last JSON was invalid:\n{last_err[:3000]}\nReturn corrected JSON only."
            continue
        sb.format = fmt  # type: ignore[assignment]
        problems = check(sb, brand, source, duration)
        if not problems:
            log("[director] claim check")
            problems = claim_check(sb, brand, source)
        if critic and not problems:
            log("[director] critic review")
            crit = llm.complete(
                (PROMPTS / "critic.md").read_text(encoding="utf-8"),
                f"TARGET: {duration}s {fmt}\nSOURCE:\n{source}\n\nAPPROVED FACTS:\n" + "\n".join(brand.facts)
                + f"\n\nSCREENS:\n{json.dumps(brand.screens, indent=1)}\n\nSTORYBOARD:\n{sb.model_dump_json(indent=1)}",
                max_tokens=2000,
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
