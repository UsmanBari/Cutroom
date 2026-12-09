"""Sound: a generated royalty-free music bed, transition whooshes, and the final mix
(voice on top, music ducked under the voice, loudness normalised for social).

Everything is deterministic (fixed seeds), so the same storyboard gives the same audio.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np
import soundfile as sf

SR = 48000


def _midi(n: float) -> float:
    return 440.0 * 2 ** ((n - 69) / 12)


def _lp_fast(x: np.ndarray, cutoff: float, passes: int = 2) -> np.ndarray:
    # moving-average approximation of a low-pass, vectorised
    k = max(1, int(SR / (cutoff * 2.2)))
    ker = np.ones(k) / k
    for _ in range(passes):
        x = np.convolve(x, ker, mode="same")
    return x


def music_bed(seconds: float, bpm: float = 100, mood: str = "uplift", seed: int = 7) -> np.ndarray:
    """Warm, modern corporate bed: pad + pluck arpeggio + soft kick/hat + sub."""
    rng = np.random.default_rng(seed)
    n = int(seconds * SR) + SR
    t = np.arange(n) / SR
    beat = 60 / bpm
    bar = 4 * beat
    # vi - IV - I - V in C (uplifting, not cheesy)
    prog = [[57, 60, 64, 69], [53, 57, 60, 65], [48, 52, 55, 60], [55, 59, 62, 67]]
    out = np.zeros(n)

    # pad: detuned sines + 2nd/3rd harmonics, chord per bar with crossfade
    pad = np.zeros(n)
    nbars = int(np.ceil(n / SR / bar)) + 1
    for b in range(nbars):
        chord = prog[b % 4]
        s, e = int(b * bar * SR), int((b + 1) * bar * SR)
        if s >= n:
            break
        e2 = min(n, e + int(0.25 * SR))
        seg_t = t[s:e2] - t[s]
        env = np.minimum(1, seg_t / 0.35) * np.minimum(1, (t[e2 - 1] - t[s:e2] + 1e-3) / 0.3)
        seg = np.zeros(e2 - s)
        for note in chord:
            f = _midi(note)
            for det in (-0.12, 0.0, 0.12):
                ff = f * 2 ** (det / 12)
                seg += np.sin(2 * np.pi * ff * seg_t) + 0.25 * np.sin(4 * np.pi * ff * seg_t) + 0.08 * np.sin(6 * np.pi * ff * seg_t)
        pad[s:e2] += seg * env
    pad = _lp_fast(pad, 1800) * 0.020

    # pluck arpeggio (8ths), enters after 1 bar
    pluck = np.zeros(n)
    step = beat / 2
    pattern = [0, 2, 1, 3, 2, 1, 3, 2]
    k = 0
    tt = bar
    while tt < n / SR - 0.5:
        b = int(tt // bar)
        chord = prog[b % 4]
        note = chord[pattern[k % 8]] + 12
        s = int(tt * SR)
        L = int(0.45 * SR)
        e = min(n, s + L)
        lt = t[s:e] - t[s]
        f = _midi(note)
        tone = (np.sin(2 * np.pi * f * lt) + 0.3 * np.sin(4 * np.pi * f * lt)) * np.exp(-lt * 9)
        pluck[s:e] += tone * (0.9 if k % 2 == 0 else 0.6)
        k += 1
        tt += step
    pluck *= 0.045

    # sub bass on chord root
    sub = np.zeros(n)
    for b in range(nbars):
        s, e = int(b * bar * SR), min(n, int((b + 1) * bar * SR))
        if s >= n:
            break
        f = _midi(prog[b % 4][0] - 12)
        lt = t[s:e] - t[s]
        sub[s:e] = np.sin(2 * np.pi * f * lt) * np.minimum(1, lt / 0.05)
    sub *= 0.06

    # drums enter after 2 bars: soft kick on 1 & 3, closed hat on off-beats
    drums = np.zeros(n)
    tt = 2 * bar
    i = 0
    while tt < n / SR - 0.3:
        s = int(tt * SR)
        if i % 2 == 0:  # kick
            L = int(0.35 * SR)
            e = min(n, s + L)
            lt = t[s:e] - t[s]
            freq = 50 + 90 * np.exp(-lt * 30)
            ph = 2 * np.pi * np.cumsum(freq) / SR
            drums[s:e] += np.sin(ph) * np.exp(-lt * 9) * 0.55
        # hat on the off-beat
        hs = int((tt + beat / 2) * SR)
        L = int(0.06 * SR)
        if hs + L < n:
            noise = rng.standard_normal(L)
            noise = noise - _lp_fast(noise, 5000, 1)
            drums[hs:hs + L] += noise * np.exp(-np.arange(L) / SR * 60) * 0.05
        tt += beat
        i += 1

    out = pad + pluck + sub + drums
    out = out[: int(seconds * SR)]
    # fade in/out
    fi, fo = int(0.6 * SR), int(1.6 * SR)
    out[:fi] *= np.linspace(0, 1, fi)
    out[-fo:] *= np.linspace(1, 0, fo)
    return out / (np.max(np.abs(out)) + 1e-9) * 0.5


def whoosh(seed: int = 3, dur: float = 0.55) -> np.ndarray:
    rng = np.random.default_rng(seed)
    L = int(dur * SR)
    noise = rng.standard_normal(L)
    # sweep band: subtract two low-passes with a moving cutoff (approximate band-pass)
    lt = np.arange(L) / L
    a = _lp_fast(noise, 2500, 1) - _lp_fast(noise, 400, 1)
    b = _lp_fast(noise, 7000, 1) - _lp_fast(noise, 1500, 1)
    mix = a * (1 - lt) + b * lt
    env = np.sin(np.pi * lt) ** 2
    return mix * env / (np.max(np.abs(mix * env)) + 1e-9) * 0.35


def mix(total: float, voice_clips: list[tuple[float, Path]], whoosh_times: list[float],
        out_wav: Path, music: str = "auto", music_file: Path | None = None,
        music_level: float = 0.55, duck_to: float = 0.22) -> Path:
    n = int(total * SR)
    voice = np.zeros(n)
    for start, path in voice_clips:
        a, sr = sf.read(path, dtype="float32")
        if a.ndim > 1:
            a = a.mean(1)
        if sr != SR:  # simple resample
            x = np.linspace(0, len(a) - 1, int(len(a) * SR / sr))
            a = np.interp(x, np.arange(len(a)), a)
        s = int(start * SR)
        e = min(n, s + len(a))
        voice[s:e] += a[: e - s]

    bed = np.zeros(n)
    if music != "none":
        if music_file and music_file.exists():
            m, sr = sf.read(music_file, dtype="float32")
            m = m.mean(1) if m.ndim > 1 else m
            if sr != SR:
                x = np.linspace(0, len(m) - 1, int(len(m) * SR / sr))
                m = np.interp(x, np.arange(len(m)), m)
            m = np.resize(m, n) if len(m) < n else m[:n]
            fo = int(1.6 * SR)
            m[-fo:] *= np.linspace(1, 0, fo)
            bed = m / (np.max(np.abs(m)) + 1e-9) * 0.5
        else:
            bed = music_bed(total)
            bed = np.pad(bed, (0, max(0, n - len(bed))))[:n]
        # duck under voice: smoothed voice envelope -> gain
        env = _lp_fast(np.abs(voice), 8, 2)
        env = env / (env.max() + 1e-9)
        active = np.clip(env * 6, 0, 1)
        active = _lp_fast(active, 3, 1)
        gain = music_level - (music_level - duck_to) * active
        bed = bed * gain

    sfx = np.zeros(n)
    w = whoosh()
    for i, wt in enumerate(whoosh_times):
        s = int((wt - 0.28) * SR)
        if s < 0 or s + len(w) >= n:
            continue
        sfx[s:s + len(w)] += w * (0.8 if i % 2 else 1.0)

    out = voice * 1.0 + bed + sfx * 0.55
    out = out / (np.max(np.abs(out)) + 1e-9) * 0.89
    stereo = np.stack([out, out], 1).astype(np.float32)
    raw = out_wav.with_suffix(".raw.wav")
    sf.write(raw, stereo, SR)
    # loudness for social platforms (-14 LUFS, -1 dBTP)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(raw), "-af", "loudnorm=I=-14:TP=-1.0:LRA=9",
                    "-ar", str(SR), str(out_wav)], check=True)
    raw.unlink(missing_ok=True)
    return out_wav
