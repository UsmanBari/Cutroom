"""Thin LLM layer with per-call configuration and .env fallback.

Callers may pass an `LLMConfig(provider, model, api_key, base_url)`. When
`config` is omitted or has no `api_key`, Cutroom falls back to server `.env`
credentials. Keys are never logged, persisted, or included in repr/errors.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import time

from .config import PROVIDER_DEFAULTS


class LLMError(RuntimeError):
    pass


@dataclass
class LLMConfig:
    provider: str = ""
    model: str = ""
    api_key: str = field(default="", repr=False)
    base_url: str = ""

    def __str__(self) -> str:
        return f"LLMConfig(provider={self.provider!r}, model={self.model!r}, has_key={bool(self.api_key)})"


def redact_secret(text: str, secret: str | None) -> str:
    if not text or not secret or len(secret.strip()) < 4:
        return text
    return text.replace(secret.strip(), "[REDACTED]")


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
        return p.strip().lower()
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "anthropic"
    if os.environ.get("GEMINI_API_KEY"):
        return "gemini"
    if os.environ.get("OPENAI_API_KEY"):
        return "openai"
    raise LLMError(
        "No LLM configured. Put GEMINI_API_KEY (free), ANTHROPIC_API_KEY or OPENAI_API_KEY in .env, "
        "save your own key in Settings, or pass --storyboard your.json"
    )


def provider_name() -> str | None:
    try:
        return _provider()
    except LLMError:
        return None


def available() -> bool:
    return provider_name() is not None


def resolve_config(config: LLMConfig | None = None) -> LLMConfig:
    """Resolve user-supplied LLMConfig or fall back to server environment."""
    if config and config.api_key.strip():
        prov = (config.provider or "gemini").strip().lower()
        if prov not in PROVIDER_DEFAULTS:
            raise LLMError(f"Unknown provider '{prov}'. Choose one of: {', '.join(PROVIDER_DEFAULTS)}")
        defaults = PROVIDER_DEFAULTS[prov]
        return LLMConfig(
            provider=prov,
            model=(config.model or "").strip() or defaults["model"],
            api_key=config.api_key.strip(),
            base_url=(config.base_url or "").strip() or defaults["base_url"],
        )

    prov = _provider()
    if prov not in PROVIDER_DEFAULTS:
        raise LLMError(f"Unknown PROMO_LLM={prov}")
    defaults = PROVIDER_DEFAULTS[prov]
    if prov == "anthropic":
        key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
        base_url = ""
    elif prov == "gemini":
        key = os.environ.get("GEMINI_API_KEY", "").strip()
        base_url = "https://generativelanguage.googleapis.com/v1beta/openai/"
    else:
        key = os.environ.get("OPENAI_API_KEY", "").strip()
        base_url = (os.environ.get("OPENAI_BASE_URL") or "").strip() or defaults["base_url"]

    if not key:
        raise LLMError(
            "No LLM configured. Put GEMINI_API_KEY (free), ANTHROPIC_API_KEY or OPENAI_API_KEY in .env, "
            "or save your own key in Settings."
        )
    model_override = config.model.strip() if (config and config.provider == prov and config.model) else ""
    model = model_override or os.environ.get("PROMO_MODEL", "").strip() or defaults["model"]
    return LLMConfig(provider=prov, model=model, api_key=key, base_url=base_url)


def classify_error(exc: Exception, secret: str = "") -> str:
    msg = redact_secret(str(exc), secret)
    low = msg.lower()
    if any(tok in low for tok in ("401", "authentication", "invalid api key", "invalid_api_key", "api key not valid", "api_key_invalid", "unauthorized")):
        return "Invalid key: your provider rejected this API key."
    if any(tok in low for tok in ("402", "insufficient_quota", "credit", "billing", "payment required")):
        return "No credit: your provider account has no remaining credit or billing enabled."
    if any(tok in low for tok in ("404", "model_not_found", "not_found_error", "does not exist", "not found for api version")):
        return "Model not found: check the model name for this provider."
    if "429" in low or "rate" in low or "quota" in low:
        return "Rate limit or quota reached (429). Wait a moment and try again."
    return msg[:300] or exc.__class__.__name__


def complete(
    system: str,
    user: str,
    images: list[Path] | None = None,
    max_tokens: int = 8000,
    config: LLMConfig | None = None,
    retry_on_rate_limit: bool = True,
) -> str:
    resolved = resolve_config(config)
    prov = resolved.provider
    images = images or []
    delays = (15, 30) if retry_on_rate_limit else ()
    attempt = 0
    while True:
        try:
            if prov == "anthropic":
                import anthropic

                client = anthropic.Anthropic(api_key=resolved.api_key, timeout=120.0)
                content: list = []
                for img in images:
                    content.append({
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": "image/jpeg" if img.suffix.lower() in (".jpg", ".jpeg") else "image/png",
                            "data": base64.b64encode(img.read_bytes()).decode(),
                        },
                    })
                content.append({"type": "text", "text": user})
                msg = client.messages.create(
                    model=resolved.model,
                    max_tokens=max_tokens,
                    system=system,
                    messages=[{"role": "user", "content": content}],
                )
                return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")

            if prov in ("openai", "gemini"):
                from openai import OpenAI

                base_url = resolved.base_url
                if prov == "gemini":
                    base_url = "https://generativelanguage.googleapis.com/v1beta/openai/"
                client = OpenAI(api_key=resolved.api_key, base_url=base_url or None, timeout=120.0)
                parts: list = [{"type": "text", "text": user}]
                for img in images:
                    mime = "image/jpeg" if img.suffix.lower() in (".jpg", ".jpeg") else "image/png"
                    parts.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{base64.b64encode(img.read_bytes()).decode()}"}})
                r = client.chat.completions.create(
                    model=resolved.model,
                    messages=[{"role": "system", "content": system}, {"role": "user", "content": parts}],
                    max_completion_tokens=max_tokens,
                )
                return r.choices[0].message.content or ""
            break
        except LLMError:
            raise
        except Exception as exc:
            classified = classify_error(exc, resolved.api_key)
            low_cls = classified.lower()
            is_transient = "(429)" in classified or any(t in low_cls for t in ("502", "503", "504", "unavailable", "overloaded"))
            if attempt < len(delays) and is_transient:
                time.sleep(delays[attempt])
                attempt += 1
                continue
            raise LLMError(classified) from exc

    raise LLMError(f"Unknown provider={prov}")


def test_key(config: LLMConfig) -> dict[str, object]:
    resolved = resolve_config(config)
    complete("Reply with OK.", "ping", max_tokens=128, config=resolved, retry_on_rate_limit=False)
    return {"ok": True, "provider": resolved.provider, "model": resolved.model}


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
