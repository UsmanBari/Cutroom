"""Central provider defaults for Cutroom LLM planning."""
from __future__ import annotations

PROVIDER_DEFAULTS: dict[str, dict[str, str]] = {
    "gemini": {
        "label": "Gemini",
        "model": "gemini-flash-latest",
        "base_url": "",
    },
    "anthropic": {
        "label": "Anthropic (Claude)",
        "model": "claude-sonnet-5-5",
        "base_url": "",
    },
    "openai": {
        "label": "OpenAI-compatible",
        "model": "gpt-5-mini",
        "base_url": "https://api.openai.com/v1",
    },
}
