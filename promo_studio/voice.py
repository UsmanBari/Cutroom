"""Voice-over with Kokoro-82M (free, Apache 2.0, runs on CPU).

Returns per-scene WAV files, real durations and approximate word timings
(used for the animated captions).
"""
from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import soundfile as sf

SR = 24000
MODEL_DIR = Path(os.environ.get("PROMO_KOKORO_DIR", Path(__file__).resolve().parent.parent / "models"))

_kokoro = None


def _engine():
    global _kokoro
    if _kokoro is None:
        from kokoro_onnx import Kokoro

        onnx, voices = MODEL_DIR / "kokoro-v1.0.onnx", MODEL_DIR / "voices-v1.0.bin"
        if not onnx.exists():
            raise FileNotFoundError(f"Kokoro model not found in {MODEL_DIR}. Run scripts/download_models.sh")
        _kokoro = Kokoro(str(onnx), str(voices))
    return _kokoro


@dataclass
class Line:
    text: str
    wav: Path | None
    duration: float
    words: list[tuple[str, float, float]] = field(default_factory=list)  # (word, start, end) relative


def _say_text(text: str) -> str:
    """Make text easier for TTS: read domains out ("jugnu.ai" -> "jugnu dot AI")."""
    t = re.sub(r"\b([a-z0-9-]+)\.(ai|io|com|org|pk|net)\b",
               lambda m: f"{m.group(1)} dot {'AI' if m.group(2) == 'ai' else m.group(2)}", text, flags=re.I)
    return t


def _phonemes(text: str, pronounce: dict[str, str]) -> str:
    """Phonemize, then swap in the brand's own pronunciations (IPA) for names
    the English voice gets wrong, e.g. {"Jugnu": "dʒˈʊɡnuː"}."""
    tok = _engine().tokenizer
    ph = tok.phonemize(text, "en-us")
    for word, ipa in pronounce.items():
        default = tok.phonemize(word, "en-us").strip(" .")
        if default and default in ph:
            ph = ph.replace(default, ipa)
    return ph


def _trim(a: np.ndarray, thr: float = 0.01) -> np.ndarray:
    idx = np.where(np.abs(a) > thr)[0]
    if len(idx) == 0:
        return a
    s, e = max(0, idx[0] - int(0.02 * SR)), min(len(a), idx[-1] + int(0.06 * SR))
    return a[s:e]


def _word_times(text: str, dur: float) -> list[tuple[str, float, float]]:
    words = text.split()
    if not words:
        return []
    weights = []
    for w in words:
        wt = len(re.sub(r"[^\w]", "", w)) + 2.2
        if re.search(r"[.!?]$", w):
            wt += 4.0
        elif re.search(r"[,;:—-]$", w):
            wt += 2.2
        weights.append(wt)
    total = sum(weights)
    t, out = 0.0, []
    for w, wt in zip(words, weights):
        d = dur * wt / total
        out.append((w, t, t + d))
        t += d
    return out


def synth(text: str, voice: str, speed: float, cache: Path, pronounce: dict[str, str] | None = None) -> Line:
    text = " ".join(text.split())
    if not text:
        return Line(text, None, 0.0)
    cache.mkdir(parents=True, exist_ok=True)
    pronounce = pronounce or {}
    key = hashlib.sha1(f"{voice}|{speed}|{text}|{sorted(pronounce.items())}".encode()).hexdigest()[:16]
    path = cache / f"vo_{key}.wav"
    if not path.exists():
        ph = _phonemes(_say_text(text), pronounce)
        samples, sr = _engine().create(ph, voice=voice, speed=speed, lang="en-us", is_phonemes=True)
        samples = _trim(np.asarray(samples, dtype=np.float32))
        assert sr == SR, sr
        sf.write(path, samples, SR)
    info = sf.info(path)
    dur = info.frames / info.samplerate
    return Line(text, path, dur, _word_times(text, dur))
