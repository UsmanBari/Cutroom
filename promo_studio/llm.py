"""Thin LLM layer. Any provider works; pick with env vars.

  PROMO_LLM=anthropic  (default if ANTHROPIC_API_KEY is set)  model: PROMO_MODEL, default claude-sonnet-5-5
  PROMO_LLM=openai     OpenAI or any OpenAI-compatible API (OpenRouter, Groq, local)
                       OPENAI_API_KEY, OPENAI_BASE_URL, PROMO_MODEL
  PROMO_LLM=gemini     Google Gemini (free key at aistudio.google.com) via its OpenAI-compatible
                       endpoint. GEMINI_API_KEY, PROMO_MODEL (default gemini-flash-latest)
Values can live in a .env file in the project root.
"""
from __future__ import annotations

import base64
import json
import os
import re
from pathlib import Path


class LLMError(RuntimeError):
    pass


def _load_dotenv() -> None:
    env = Path(__file__).resolve().parent.parent / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()


def _provider() -> str:
    p = os.environ.get("PROMO_LLM")
    if p:
        return p
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "anthropic"
    if os.environ.get("GEMINI_API_KEY"):
        return "gemini"
    if os.environ.get("OPENAI_API_KEY"):
        return "openai"
    raise LLMError(
        "No LLM configured. Put GEMINI_API_KEY (free), ANTHROPIC_API_KEY or OPENAI_API_KEY in .env, "
        "or skip the director by passing --storyboard your.json"
    )


def provider_name() -> str | None:
    try:
        return _provider()
    except LLMError:
        return None


def available() -> bool:
    return provider_name() is not None


def complete(system: str, user: str, images: list[Path] | None = None, max_tokens: int = 8000) -> str:
    prov = _provider()
    images = images or []
    if prov == "anthropic":
        import anthropic

        client = anthropic.Anthropic(timeout=60.0)
        content: list = []
        for img in images:
            content.append({
                "type": "image",
                "source": {"type": "base64", "media_type": "image/jpeg" if img.suffix.lower() in (".jpg", ".jpeg") else "image/png",
                           "data": base64.b64encode(img.read_bytes()).decode()},
            })
        content.append({"type": "text", "text": user})
        msg = client.messages.create(
            model=os.environ.get("PROMO_MODEL", "claude-sonnet-5-5"),
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": content}],
        )
        return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")

    if prov in ("openai", "gemini"):
        from openai import OpenAI

        if prov == "gemini":
            client = OpenAI(api_key=os.environ["GEMINI_API_KEY"],
                            base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
                            timeout=60.0)
            default_model = "gemini-flash-latest"
        else:
            client = OpenAI(base_url=os.environ.get("OPENAI_BASE_URL") or None, timeout=60.0)
            default_model = "gpt-5-mini"
        parts: list = [{"type": "text", "text": user}]
        for img in images:
            mime = "image/jpeg" if img.suffix.lower() in (".jpg", ".jpeg") else "image/png"
            parts.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{base64.b64encode(img.read_bytes()).decode()}"}})
        r = client.chat.completions.create(
            model=os.environ.get("PROMO_MODEL", default_model),
            messages=[{"role": "system", "content": system}, {"role": "user", "content": parts}],
            max_completion_tokens=max_tokens,
        )
        return r.choices[0].message.content or ""

    raise LLMError(f"Unknown PROMO_LLM={prov}")


def extract_json(text: str) -> dict:
    """Pull the first JSON object out of a model reply (handles ```json fences)."""
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    raw = m.group(1) if m else text[text.find("{"): text.rfind("}") + 1]
    try:
        return json.loads(raw)
    except json.JSONDecodeError as e:
        raise LLMError(f"Model did not return valid JSON: {e}") from e


def extract_code(text: str) -> str:
    m = re.search(r"```(?:python)?\s*(.*?)```", text, re.S)
    return (m.group(1) if m else text).strip()
