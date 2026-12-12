"""Voice-over with Kokoro-82M (free, Apache 2.0, runs on CPU).

Returns per-scene WAV files, real durations, and per-word timestamps aligned from
Kokoro's native duration predictions (`create_timed`), with optional WhisperX fallback
and weighted duration estimation only as a last resort.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import soundfile as sf

SR = 24000
VOICE_CHAIN_VERSION = "v3"
MODEL_DIR = Path(os.environ.get("PROMO_KOKORO_DIR", Path(__file__).resolve().parent.parent / "models"))

# Top graded unblended Kokoro voices (clean, natural prosody without blend flatness).
RECOMMENDED_VOICES: tuple[str, ...] = ("af_heart", "af_bella", "am_michael", "bm_george")
DEFAULT_LEARN_VOICE = "af_heart"

# Studio blended voices: custom linear combinations of Kokoro 256-d style embeddings.
VOICE_BLENDS: dict[str, list[tuple[str, float]]] = {
    "blend_spark": [("af_nova", 0.62), ("af_bella", 0.38)],
    "blend_hype": [("am_puck", 0.58), ("am_fenrir", 0.42)],
    "blend_story": [("bm_fable", 0.58), ("am_liam", 0.42)],
    "blend_velvet": [("af_sky", 0.55), ("af_jessica", 0.45)],
}

# IPA overrides (verified against Kokoro tokenizer vocabulary) for maths & ML terms TTS mispronounces.
LEARN_PRONOUNCE: dict[str, str] = {
    "eigenvector": "ˈaɪɡənvˌɛktɚ",
    "softmax": "sˈɔftmˌæks",
    "sigma": "sˈɪɡmə",
    "mu": "mjˈuː",
    "x-bar": "ˈɛks bˈɑːɹ",
    "ReLU": "ɹˈɛluː",
    "Adam": "ˈædəm",
    "PCA": "pˌiːsˌiːˈeɪ",
    "logits": "lˈoʊdʒɪts",
    "gradient": "ɡɹˈeɪdiənt",
}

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
    timing_source: str = "kokoro"  # "kokoro" | "whisperx" | "estimated"


def _say_text(text: str) -> str:
    """Make text easier for TTS: read domains out ("jugnu.ai" -> "jugnu dot AI")."""
    t = re.sub(
        r"\b([a-z0-9-]+)\.(ai|io|com|org|pk|net)\b",
        lambda m: f"{m.group(1)} dot {'AI' if m.group(2) == 'ai' else m.group(2)}",
        text,
        flags=re.I,
    )
    return t


def _phonemes(text: str, pronounce: dict[str, str]) -> str:
    """Phonemize, then swap in custom pronunciations (IPA), e.g. {'Jugnu': 'dʒˈʊɡnuː'}."""
    tok = _engine().tokenizer
    if not pronounce:
        return tok.phonemize(text, "en-us")
    # Split on exact whole-word/token matches first so sentence-level espeak coarticulation never hides an override.
    pattern = re.compile(
        r"(?<!\w)(" + "|".join(re.escape(w) for w in sorted(pronounce, key=len, reverse=True)) + r")(?!\w)",
        flags=re.I,
    )
    canon = {w.lower(): ipa for w, ipa in pronounce.items()}
    pieces: list[str] = []
    pos = 0
    matched_any = False
    for m in pattern.finditer(text):
        matched_any = True
        before = text[pos : m.start()].strip()
        if before:
            pieces.append(tok.phonemize(before, "en-us").strip())
        pieces.append(canon[m.group(1).lower()].strip())
        pos = m.end()
    if matched_any:
        tail = text[pos:].strip()
        if tail:
            pieces.append(tok.phonemize(tail, "en-us").strip())
        return " ".join(p for p in pieces if p)
    ph = tok.phonemize(text, "en-us")
    for word, ipa in pronounce.items():
        default = tok.phonemize(word, "en-us").strip(" .")
        if default and default in ph:
            ph = ph.replace(default, ipa)
    return ph


def _resolve_voice_arg(eng, voice_id: str):
    """Resolve either a native Kokoro voice name or a custom studio blended style embedding."""
    if voice_id in VOICE_BLENDS:
        acc = None
        for comp_id, weight in VOICE_BLENDS[voice_id]:
            vec = np.asarray(eng.get_voice_style(comp_id), dtype=np.float32) * float(weight)
            acc = vec if acc is None else (acc + vec)
        return acc
    # Also support ad-hoc "af_nova+af_bella" syntax
    if "+" in voice_id:
        parts = [p.strip() for p in voice_id.split("+") if p.strip()]
        if len(parts) >= 2:
            w = 1.0 / len(parts)
            acc = None
            for p in parts:
                vec = np.asarray(eng.get_voice_style(p), dtype=np.float32) * w
                acc = vec if acc is None else (acc + vec)
            return acc
    return voice_id


def _polish_voice(a: np.ndarray, sr: int = SR, polish: str | bool = "gentle") -> np.ndarray:
    """Clean vocal conditioning preserving exact sample count by default.

    - polish="gentle" (default): smooth 80 Hz FFT high-pass + clean loudness normalization (zero synthetic saturation).
    - polish="full"/True: adds 2.5-6 kHz presence lift + soft-knee harmonic saturation.
    """
    if len(a) < 64:
        return a.astype(np.float32)
    x = a.astype(np.float64) - float(np.mean(a))
    # Smooth 80 Hz high-pass via zero-phase rfft cosine taper (< 0.5 ms CPU)
    freqs = np.fft.rfftfreq(len(x), d=1.0 / sr)
    spec = np.fft.rfft(x)
    taper = np.clip((freqs - 55.0) / 50.0, 0.0, 1.0)
    hp = np.fft.irfft(spec * (0.5 - 0.5 * np.cos(np.pi * taper)), n=len(x))

    mode = "full" if polish is True or str(polish).lower() == "full" else "gentle"
    if mode == "full":
        k_pr = max(3, int(sr / 5400)) | 1
        dull = np.convolve(hp, np.ones(k_pr) / k_pr, mode="same")
        bright = hp + 0.42 * (hp - dull)
        peak = float(np.max(np.abs(bright)))
        if peak > 1e-6:
            normed = bright / peak
            drive = 1.30
            shaped = np.tanh(normed * drive) / np.tanh(drive) * 0.94
            return shaped.astype(np.float32)
        return bright.astype(np.float32)

    # Gentle loudness normalization toward clean spoken target (-17 dBFS RMS with -0.9 dBFS peak ceiling)
    active = np.abs(hp) > 0.012
    rms = float(np.sqrt(np.mean(hp[active] ** 2))) if np.any(active) else float(np.sqrt(np.mean(hp ** 2)))
    if rms > 1e-6:
        hp = hp * (0.145 / rms)
    peak = float(np.max(np.abs(hp)))
    if peak > 0.90:
        hp = hp * (0.90 / peak)
    return hp.astype(np.float32)


def _apply_emphasis_stress(
    samples: np.ndarray,
    word_spans: list[tuple[str, float, float]],
    emphasis: list[str],
    sr: int = SR,
) -> tuple[np.ndarray, list[tuple[str, float, float]]]:
    """Give emphasized words a subtle micro-breath lead + gentle 1.09x stretch & +1.1 dB lift."""
    if not emphasis or not word_spans or len(samples) < sr * 0.2:
        return samples, word_spans
    targets = {re.sub(r"[^\w-]+", "", w.lower()) for item in emphasis for w in str(item).split() if w.strip()}
    if not targets:
        return samples, word_spans

    out_chunks: list[np.ndarray] = []
    updated_spans: list[tuple[str, float, float]] = []
    cursor_in = 0
    shift_s = 0.0
    for w, a, b in word_spans:
        norm_w = re.sub(r"[^\w-]+", "", w.lower())
        i0 = max(cursor_in, min(len(samples), int(round(a * sr))))
        i1 = max(i0, min(len(samples), int(round(b * sr))))
        if norm_w in targets and (i1 - i0) > int(0.08 * sr):
            if i0 > cursor_in:
                out_chunks.append(samples[cursor_in:i0])
            # Micro-breath 22 ms before stressed word + gentle ~0.92x speed dip & +1.1 dB emphasis
            breath_n = int(0.022 * sr)
            out_chunks.append(np.zeros(breath_n, dtype=np.float32))
            seg = samples[i0:i1].astype(np.float32)
            new_n = max(len(seg) + 1, int(round(len(seg) / 0.92)))
            stretched = np.interp(np.linspace(0.0, len(seg) - 1, new_n), np.arange(len(seg)), seg).astype(np.float32) * 1.12
            stretched = np.clip(stretched, -0.95, 0.95)
            out_chunks.append(stretched)
            extra_s = (breath_n + len(stretched) - (i1 - i0)) / sr
            updated_spans.append((w, round(a + shift_s + breath_n / sr, 4), round(b + shift_s + extra_s, 4)))
            shift_s += extra_s
            cursor_in = i1
        else:
            updated_spans.append((w, round(a + shift_s, 4), round(b + shift_s, 4)))
    if cursor_in < len(samples):
        out_chunks.append(samples[cursor_in:])
    if not out_chunks:
        return samples, word_spans
    merged = np.concatenate(out_chunks).astype(np.float32)
    return merged, updated_spans


def _trim_bounds(a: np.ndarray, thr: float = 0.01) -> tuple[int, int]:
    idx = np.where(np.abs(a) > thr)[0]
    if len(idx) == 0:
        return 0, len(a)
    return max(0, int(idx[0]) - int(0.015 * SR)), min(len(a), int(idx[-1]) + int(0.045 * SR))


def _trim(a: np.ndarray, thr: float = 0.01) -> np.ndarray:
    s, e = _trim_bounds(a, thr)
    return a[s:e]


def _word_times(text: str, dur: float) -> list[tuple[str, float, float]]:
    """Estimated weighted word spans (last-resort fallback only)."""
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


def _align_phoneme_timings(
    words: list[str],
    timings: list,
    pronounce: dict[str, str],
    trim_s: float,
    dur: float,
) -> list[tuple[str, float, float]]:
    """Map native Kokoro per-phoneme Timing spans onto displayed source words."""
    if not words or not timings:
        return []
    # Split native phoneme Timing stream on space tokens into spoken phoneme groups.
    groups: list[tuple[str, float, float]] = []
    cur_chars: list[str] = []
    cur_start: float | None = None
    cur_end: float = 0.0
    for tm in timings:
        s_t = max(0.0, min(dur, float(tm.start) - trim_s))
        e_t = max(s_t, min(dur, float(tm.end) - trim_s))
        if tm.phoneme == " ":
            if cur_chars and cur_start is not None:
                groups.append(("".join(cur_chars), cur_start, cur_end))
                cur_chars, cur_start = [], None
        else:
            if cur_start is None:
                cur_start = s_t
            cur_end = e_t
            cur_chars.append(tm.phoneme)
    if cur_chars and cur_start is not None:
        groups.append(("".join(cur_chars), cur_start, cur_end))

    if not groups:
        return _word_times(" ".join(words), dur)

    # Count how many phoneme groups each original word expands to (e.g., "jugnu.ai" -> 3 groups).
    group_counts: list[int] = []
    ph_lengths: list[int] = []
    for w in words:
        ph_w = _phonemes(_say_text(w), pronounce).strip()
        parts = [p for p in ph_w.split() if p]
        group_counts.append(max(1, len(parts)))
        ph_lengths.append(max(1, sum(len(p) for p in parts)))

    if sum(group_counts) == len(groups):
        out: list[tuple[str, float, float]] = []
        idx = 0
        for w, cnt in zip(words, group_counts):
            slice_g = groups[idx : idx + cnt]
            idx += cnt
            out.append((w, slice_g[0][1], max(slice_g[0][1] + 0.02, slice_g[-1][2])))
        return out

    # Fallback monotonic mapping by phoneme character length across all timed non-space phonemes.
    non_space = [
        (tm.phoneme, max(0.0, min(dur, float(tm.start) - trim_s)), max(0.0, min(dur, float(tm.end) - trim_s)))
        for tm in timings
        if tm.phoneme != " "
    ]
    if not non_space:
        return _word_times(" ".join(words), dur)
    total_ph = sum(ph_lengths)
    n_tok = len(non_space)
    out = []
    cursor = 0
    acc = 0
    for i, (w, plen) in enumerate(zip(words, ph_lengths)):
        acc += plen
        target_end = n_tok if i == len(words) - 1 else min(n_tok, max(cursor + 1, round(n_tok * acc / total_ph)))
        seg = non_space[cursor:target_end] if cursor < n_tok else [non_space[-1]]
        cursor = target_end
        st = seg[0][1]
        en = max(st + 0.02, seg[-1][2])
        out.append((w, st, en))
    return out


def _whisperx_align(wav_path: Path, text: str) -> list[tuple[str, float, float]] | None:
    """Optional forced alignment fallback via WhisperX CPU int8 (only if explicitly enabled & installed)."""
    if os.environ.get("PROMO_WHISPERX", "0") != "1":
        return None
    try:
        import whisperx  # type: ignore

        model_a, metadata = whisperx.load_align_model(language_code="en", device="cpu")
        audio = whisperx.load_audio(str(wav_path))
        dur = len(audio) / 16000.0
        res = whisperx.align([{"text": text, "start": 0.0, "end": dur}], model_a, metadata, audio, "cpu")
        words = res.get("word_segments", [])
        if len(words) == len(text.split()):
            return [(w_raw, float(seg["start"]), float(seg["end"])) for w_raw, seg in zip(text.split(), words)]
    except Exception:
        return None
    return None


def synth(
    text: str,
    voice: str,
    speed: float,
    cache: Path,
    pronounce: dict[str, str] | None = None,
    *,
    polish: str | bool = "gentle",
    sentence_pause: float = 0.14,
    clause_pause: float = 0.05,
    emphasis: list[str] | None = None,
) -> Line:
    text = " ".join(text.split())
    if not text:
        return Line(text, None, 0.0)
    cache.mkdir(parents=True, exist_ok=True)
    pronounce = pronounce or {}
    emp_list = [str(x).strip() for x in (emphasis or []) if str(x).strip()]
    polish_mode = os.environ.get("PROMO_VOICE_POLISH", "full" if polish is True or str(polish).lower() == "full" else "gentle").lower()
    key = hashlib.sha1(
        f"{VOICE_CHAIN_VERSION}|{voice}|{speed}|{polish_mode}|{sentence_pause:.2f}|{clause_pause:.2f}|{emp_list}|{text}|{sorted(pronounce.items())}".encode()
    ).hexdigest()[:16]
    wav_path = cache / f"vo_{key}.wav"
    words_path = cache / f"vo_{key}.words.json"

    if wav_path.exists() and words_path.exists():
        meta = json.loads(words_path.read_text(encoding="utf-8"))
        words = [(str(w), float(a), float(b)) for w, a, b in meta.get("words", [])]
        return Line(text, wav_path, float(meta["duration"]), words, str(meta.get("timing_source", "kokoro")))

    eng = _engine()
    voice_arg = _resolve_voice_arg(eng, voice)
    ph = _phonemes(_say_text(text), pronounce)
    if eng.has_timings:
        samples, sr, spoken = eng.create_timed(
            ph,
            voice=voice_arg,
            speed=speed,
            lang="en-us",
            is_phonemes=True,
            trim=True,
            sentence_pause=sentence_pause,
            clause_pause=clause_pause,
        )
        samples = np.asarray(samples, dtype=np.float32)
        s_idx, e_idx = _trim_bounds(samples)
        trimmed = _polish_voice(samples[s_idx:e_idx], sr, polish=polish_mode)
        trim_s = s_idx / sr
        dur = len(trimmed) / sr
        assert sr == SR, sr
        word_spans = _align_phoneme_timings(text.split(), spoken, pronounce, trim_s, dur)
        if emp_list:
            trimmed, word_spans = _apply_emphasis_stress(trimmed, word_spans, emp_list, sr)
            dur = len(trimmed) / sr
        sf.write(wav_path, trimmed, SR)
        src = "kokoro"
    else:
        if not wav_path.exists():
            samples, sr = eng.create(ph, voice=voice_arg, speed=speed, lang="en-us", is_phonemes=True)
            samples = _polish_voice(_trim(np.asarray(samples, dtype=np.float32)), sr, polish=polish_mode)
            assert sr == SR, sr
            sf.write(wav_path, samples, SR)
        info = sf.info(wav_path)
        dur = info.frames / info.samplerate
        wx = _whisperx_align(wav_path, text)
        if wx is not None:
            word_spans, src = wx, "whisperx"
        else:
            word_spans, src = _word_times(text, dur), "estimated"

    words_path.write_text(
        json.dumps({"duration": dur, "timing_source": src, "words": word_spans}, indent=1),
        encoding="utf-8",
    )
    return Line(text, wav_path, dur, word_spans, src)
