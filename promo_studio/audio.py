"""Sound: deterministic studio music beds (multi-mood, beat-1 groove), crisp transition
accents + opening hook drop, and broadcast mix (-14 LUFS social loudness).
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
    k = max(1, int(SR / (cutoff * 2.2)))
    ker = np.ones(k) / k
    for _ in range(passes):
        x = np.convolve(x, ker, mode="same")
    return x


def music_bed(seconds: float, bpm: float | None = None, mood: str = "curious", seed: int = 7) -> np.ndarray:
    """Energetic, modern royalty-free studio groove starting right on beat 1 (no dead intro).

    Moods:
    - "curious" (114 BPM): Kurzgesagt/Vox-style bright marimba plucks, warm electric-piano chords,
      bouncy bass, and crisp light percussion from bar 0.
    - "upbeat" (122 BPM): Punchy creator/product groove — tight kick, snappy clap on 2 & 4,
      16th-note shaker, warm synth stabs, and driving bass.
    - "cinematic" (116 BPM): Driving pulse bass, shimmering 16th arpeggio, warm lush pad, and deep kicks.
    """
    rng = np.random.default_rng(seed)
    mood_key = (mood or "curious").lower()
    if bpm is None:
        bpm = {"upbeat": 122.0, "cinematic": 116.0}.get(mood_key, 114.0)

    n = int(seconds * SR) + SR
    t = np.arange(n) / SR
    beat = 60.0 / bpm
    bar = 4.0 * beat

    if mood_key == "upbeat":
        # Bright F - G - Em - Am in C/Am (modern uplifting pop-tech)
        prog = [[53, 57, 60, 64], [55, 59, 62, 67], [52, 55, 59, 64], [57, 60, 64, 69]]
    elif mood_key == "cinematic":
        # Dm9 - Bbmaj7 - Fmaj7 - Csus4 (epic modern motion-design pulse)
        prog = [[50, 53, 57, 60, 64], [46, 50, 53, 57], [53, 57, 60, 64], [48, 53, 55, 60]]
    else:
        # Cmaj9 - Am9 - Fmaj7 - G6 (bright, curious, optimistic daylight feel)
        prog = [[48, 52, 55, 59, 62], [57, 60, 64, 67], [53, 57, 60, 64], [55, 59, 62, 64]]

    nbars = int(np.ceil(n / SR / bar)) + 1

    # 1. Warm Rhodes / Lush Chords
    pad = np.zeros(n)
    for b in range(nbars):
        chord = prog[b % len(prog)]
        s, e = int(b * bar * SR), int((b + 1) * bar * SR)
        if s >= n:
            break
        e2 = min(n, e + int(0.22 * SR))
        seg_t = t[s:e2] - t[s]
        attack = np.minimum(1.0, seg_t / 0.04)
        decay = 0.55 + 0.45 * np.exp(-seg_t * 2.2)
        tail = np.minimum(1.0, (t[e2 - 1] - t[s:e2] + 1e-3) / 0.22)
        env = attack * decay * tail
        seg = np.zeros(e2 - s)
        for note in chord:
            f = _midi(note)
            for det in (-0.08, 0.08):
                ff = f * 2 ** (det / 12)
                seg += np.sin(2 * np.pi * ff * seg_t) + 0.28 * np.sin(4 * np.pi * ff * seg_t) * np.exp(-seg_t * 4.0)
        pad[s:e2] += seg * env
    pad = _lp_fast(pad, 2400) * 0.022

    # 2. Bright Marimba / Synth Arpeggio starting immediately on beat 1!
    pluck = np.zeros(n)
    sub_div = 4 if mood_key in ("upbeat", "cinematic") else 2  # 16ths or bouncy syncopated 8ths
    step = beat / sub_div
    pattern = [0, 2, 1, 3, 2, 3, 1, 2]
    accents = [1.0, 0.55, 0.78, 0.62, 0.92, 0.50, 0.82, 0.60]
    k = 0
    tt = 0.0
    while tt < n / SR - 0.35:
        b = int(tt // bar)
        chord = prog[b % len(prog)]
        note = chord[pattern[k % len(pattern)] % len(chord)] + 12
        s = int(tt * SR)
        L = int(0.36 * SR)
        e = min(n, s + L)
        lt = t[s:e] - t[s]
        f = _midi(note)
        # Marimba/kalimba-like woody harmonic ping (fundamental + 4th harmonic fast decay)
        tone = (
            np.sin(2 * np.pi * f * lt) * np.exp(-lt * 10.5)
            + 0.42 * np.sin(2 * np.pi * (f * 2.0) * lt) * np.exp(-lt * 18.0)
            + 0.18 * np.sin(2 * np.pi * (f * 3.0) * lt) * np.exp(-lt * 28.0)
        )
        pluck[s:e] += tone * accents[k % len(accents)]
        k += 1
        tt += step
    pluck *= 0.062 if mood_key != "cinematic" else 0.052

    # 3. Rhythmic Bassline (bouncy 8th pulse instead of flat drone)
    bass = np.zeros(n)
    bstep = beat / 2.0
    bt = 0.0
    bi = 0
    bass_vel = [1.0, 0.45, 0.75, 0.60, 0.95, 0.45, 0.80, 0.55]
    while bt < n / SR - 0.25:
        b = int(bt // bar)
        root = prog[b % len(prog)][0] - 12
        s = int(bt * SR)
        L = int(min(bstep * 0.92, 0.32) * SR)
        e = min(n, s + L)
        lt = t[s:e] - t[s]
        f = _midi(root + (12 if (bi % 8 == 3 and mood_key == "upbeat") else 0))
        env = np.minimum(1.0, lt / 0.008) * np.exp(-lt * 5.5)
        wave = np.sin(2 * np.pi * f * lt) + 0.35 * np.tanh(2.2 * np.sin(2 * np.pi * f * lt))
        bass[s:e] += wave * env * bass_vel[bi % len(bass_vel)]
        bt += bstep
        bi += 1
    bass = _lp_fast(bass, 420, 1) * 0.075

    # 4. Crisp Studio Drums starting immediately at bar 0!
    drums = np.zeros(n)
    tt = 0.0
    beat_idx = 0
    while tt < n / SR - 0.25:
        s = int(tt * SR)
        # Kick on every beat in upbeat, or 1, 2.5, 3 in curious/cinematic
        is_kick = True if mood_key == "upbeat" else (beat_idx % 2 == 0)
        if is_kick:
            L = int(0.26 * SR)
            e = min(n, s + L)
            lt = t[s:e] - t[s]
            freq = 48.0 + 115.0 * np.exp(-lt * 38.0)
            ph = 2 * np.pi * np.cumsum(freq) / SR
            click = np.exp(-lt * 140.0) * 0.25
            drums[s:e] += (np.sin(ph) * np.exp(-lt * 11.5) + click) * 0.58

        # Snappy rim / clap on beats 2 & 4
        if beat_idx % 4 in (1, 3):
            L = int(0.11 * SR)
            e = min(n, s + L)
            lt = np.arange(e - s) / SR
            snap_noise = rng.standard_normal(e - s)
            snap_bp = _lp_fast(snap_noise, 4800, 1) - _lp_fast(snap_noise, 900, 1)
            body = np.sin(2 * np.pi * (380 if mood_key == "curious" else 240) * lt) * np.exp(-lt * 55.0)
            gain = 0.22 if mood_key == "upbeat" else 0.15
            drums[s:e] += (snap_bp * np.exp(-lt * 38.0) + 0.45 * body) * gain

        # 16th-note shaker / crisp hat groove
        for sub_h, h_gain in ((0.5, 0.065), (0.75, 0.032)):
            hs = int((tt + beat * sub_h) * SR)
            L = int(0.045 * SR)
            if hs + L < n:
                noise = rng.standard_normal(L)
                hi = noise - _lp_fast(noise, 5600, 1)
                drums[hs : hs + L] += hi * np.exp(-np.arange(L) / SR * 75.0) * h_gain

        tt += beat
        beat_idx += 1

    out = pad + pluck + bass + drums
    out = out[: int(seconds * SR)]
    fi, fo = int(0.12 * SR), min(len(out) // 3, int(1.4 * SR))
    if fi > 1:
        out[:fi] *= np.linspace(0.25, 1.0, fi)
    if fo > 1:
        out[-fo:] *= np.linspace(1.0, 0.0, fo)
    return out / (np.max(np.abs(out)) + 1e-9) * 0.54


def whoosh(seed: int = 3, dur: float = 0.42, pitch: float = 1.0) -> np.ndarray:
    """Airy modern motion-design swoosh + subtle tonal shimmer pop."""
    rng = np.random.default_rng(seed)
    L = int(dur * SR)
    lt = np.arange(L) / L
    sec_t = np.arange(L) / SR
    noise = rng.standard_normal(L)
    a = _lp_fast(noise, 2600, 1) - _lp_fast(noise, 500, 1)
    b = _lp_fast(noise, 8200, 1) - _lp_fast(noise, 1800, 1)
    sweep = a * (1 - lt) + b * lt
    env = np.sin(np.pi * lt) ** 2.2
    # Crisp tactile pop right at the transition apex
    apex = int(L * 0.54)
    pop_len = min(int(0.055 * SR), L - apex)
    pop = np.zeros(L)
    if pop_len > 8:
        pt = np.arange(pop_len) / SR
        f_pop = 520.0 * pitch + 320.0 * np.exp(-pt * 70.0)
        pop[apex : apex + pop_len] = np.sin(2 * np.pi * np.cumsum(f_pop) / SR) * np.exp(-pt * 48.0) * 0.35
    sig = sweep * env
    sig = sig / (np.max(np.abs(sig)) + 1e-9) * 0.28 + pop
    return sig


def hook_accent(dur: float = 0.48) -> np.ndarray:
    """Subtle warm opening impact + bright harmonic sparkle on frame 0."""
    L = int(dur * SR)
    t = np.arange(L) / SR
    freq = 58.0 + 130.0 * np.exp(-t * 28.0)
    sub = np.sin(2 * np.pi * np.cumsum(freq) / SR) * np.exp(-t * 7.5) * 0.32
    chime = (
        np.sin(2 * np.pi * _midi(72) * t) * np.exp(-t * 9.0)
        + 0.6 * np.sin(2 * np.pi * _midi(79) * t) * np.exp(-t * 11.0)
    ) * 0.10
    return sub + chime


def sfx_hook_impact(dur: float = 0.34, seed: int = 1) -> np.ndarray:
    """Crisp frame-0 sub impact + transient pop (CC0 procedural DSP)."""
    rng = np.random.default_rng(seed)
    L = max(32, int(dur * SR))
    t = np.arange(L) / SR
    freq = 48.0 + 145.0 * np.exp(-t * 36.0)
    body = np.sin(2 * np.pi * np.cumsum(freq) / SR) * np.exp(-t * 10.5)
    click = (_lp_fast(rng.standard_normal(L), 3400, 1)) * np.exp(-t * 90.0) * 0.35
    sig = body * 0.80 + click
    return sig / (np.max(np.abs(sig)) + 1e-9) * 0.72


def sfx_thud(impact: float = 1.0, dur: float = 0.36, seed: int = 7) -> np.ndarray:
    """Low physical thud scaled cleanly by impact speed/mass."""
    rng = np.random.default_rng(seed)
    amp = float(np.clip(impact, 0.25, 1.35))
    L = max(32, int(dur * SR))
    t = np.arange(L) / SR
    f0 = 115.0 + 45.0 * min(1.0, amp)
    freq = 42.0 + f0 * np.exp(-t * 26.0)
    sub = np.sin(2 * np.pi * np.cumsum(freq) / SR) * np.exp(-t * 9.0)
    wood = (_lp_fast(rng.standard_normal(L), 950, 1) - _lp_fast(rng.standard_normal(L), 140, 1)) * np.exp(-t * 34.0) * 0.45
    sig = sub * 0.82 + wood
    return sig / (np.max(np.abs(sig)) + 1e-9) * min(0.85, 0.45 * amp)


def sfx_tick(pitch_ratio: float = 1.0, dur: float = 0.09) -> np.ndarray:
    """Crisp mechanical gradient-step tick; pitch_ratio rises as loss drops or falls on divergence."""
    pr = float(np.clip(pitch_ratio, 0.45, 2.2))
    L = max(32, int(dur * SR))
    t = np.arange(L) / SR
    f = 480.0 * pr
    env = np.minimum(1.0, t / 0.002) * np.exp(-t * 58.0)
    tone = np.sin(2 * np.pi * f * t) + 0.38 * np.sin(2 * np.pi * f * 2.4 * t) * np.exp(-t * 90.0)
    sig = tone * env
    return sig / (np.max(np.abs(sig)) + 1e-9) * 0.48


def sfx_chime(dur: float = 0.58) -> np.ndarray:
    """Warm two-note major-fifth chime for eigenvector / 'aha' reveal beats."""
    L = max(32, int(dur * SR))
    t = np.arange(L) / SR
    sig = np.zeros(L)
    notes = ((0.0, _midi(76), 0.75), (0.11, _midi(83), 1.0))  # E5 -> B5 open fifth
    for onset, freq, vel in notes:
        s = int(onset * SR)
        if s >= L:
            continue
        lt = t[: L - s]
        env = np.minimum(1.0, lt / 0.008) * np.exp(-lt * 6.5)
        tone = np.sin(2 * np.pi * freq * lt) + 0.28 * np.sin(2 * np.pi * freq * 2.0 * lt) * np.exp(-lt * 14.0)
        sig[s:] += tone * env * vel
    return sig / (np.max(np.abs(sig)) + 1e-9) * 0.52


def sfx_warning_pulse(dur: float = 0.34) -> np.ndarray:
    """Short clean low double pulse for threshold/divergence alerts (x-bar > 0.5, eta > 2/L)."""
    L = max(32, int(dur * SR))
    sig = np.zeros(L)
    for onset in (0.0, 0.14):
        s = int(onset * SR)
        plen = min(int(0.11 * SR), L - s)
        if plen <= 8:
            continue
        pt = np.arange(plen) / SR
        env = np.sin(np.pi * pt / (plen / SR)) ** 1.4
        sig[s : s + plen] += (np.sin(2 * np.pi * 118.0 * pt) + 0.32 * np.sin(2 * np.pi * 236.0 * pt)) * env
    return sig / (np.max(np.abs(sig)) + 1e-9) * 0.55


def measure_loudness(media_path: Path) -> dict[str, float]:
    """Measure integrated LUFS (I) and true peak (dBTP) via FFmpeg loudnorm filter."""
    import json
    import re

    p = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-i",
            str(media_path),
            "-af",
            "loudnorm=I=-14:TP=-1.0:LRA=9:print_format=json",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    txt = (p.stderr or "") + (p.stdout or "")
    m = re.search(r"(\{[\s\S]*\"input_i\"[\s\S]*\})", txt)
    if not m:
        return {}
    data = json.loads(m.group(1))
    return {
        "lufs": float(data.get("input_i", -14.0)),
        "true_peak_dbtp": float(data.get("input_tp", -1.0)),
        "lra": float(data.get("input_lra", 0.0)),
        "threshold": float(data.get("input_thresh", -24.0)),
        "offset": float(data.get("target_offset", 0.0)),
    }


def mix(
    total: float,
    voice_clips: list[tuple[float, Path]],
    whoosh_times: list[float],
    out_wav: Path,
    music: str = "auto",
    music_file: Path | None = None,
    music_level: float = 0.55,
    duck_to: float = 0.22,
    mood: str = "curious",
    sfx_events: list[dict] | None = None,
    sfx_level: str = "subtle",
) -> Path:
    n = int(total * SR)
    voice_l = np.zeros(n)
    for start, path in voice_clips:
        a, sr = sf.read(path, dtype="float32")
        if a.ndim > 1:
            a = a.mean(1)
        if sr != SR:
            x = np.linspace(0, len(a) - 1, int(len(a) * SR / sr))
            a = np.interp(x, np.arange(len(a)), a)
        s = int(start * SR)
        e = min(n, s + len(a))
        if e > s:
            voice_l[s:e] += a[: e - s]

    active_mask = np.abs(voice_l) > 0.015
    voice_rms = float(np.sqrt(np.mean(voice_l[active_mask] ** 2))) if np.any(active_mask) else 0.145

    bed_l = np.zeros(n)
    bed_r = np.zeros(n)
    if music != "none":
        if music_file and music_file.exists():
            m, sr = sf.read(music_file, dtype="float32")
            m = m.mean(1) if m.ndim > 1 else m
            if sr != SR:
                x = np.linspace(0, len(m) - 1, int(len(m) * SR / sr))
                m = np.interp(x, np.arange(len(m)), m)
            m = np.resize(m, n) if len(m) < n else m[:n]
            fo = min(n // 3, int(1.4 * SR))
            if fo > 1:
                m[-fo:] *= np.linspace(1, 0, fo)
            mono_bed = m / (np.max(np.abs(m)) + 1e-9) * 0.52
        else:
            mono_bed = music_bed(total, mood=mood)
            mono_bed = np.pad(mono_bed, (0, max(0, n - len(mono_bed))))[:n]

        # Normalize bed RMS relative to voice RMS so active sidechain ducks ~8 dB under speech
        bed_rms = float(np.sqrt(np.mean(mono_bed ** 2))) + 1e-9
        mono_bed = mono_bed * ((voice_rms * 0.68) / bed_rms)

        # Subtle Haas stereo widening on the music bed while keeping voice dead-centre
        haas = int(0.011 * SR)
        hi_side = mono_bed - _lp_fast(mono_bed, 450, 1)
        delayed = np.concatenate([np.zeros(haas), hi_side[:-haas]]) if n > haas else hi_side
        bed_l = mono_bed + 0.16 * delayed
        bed_r = mono_bed - 0.16 * delayed

        # Responsive sidechain ducking (~8 dB below un-ducked level when voice speaks)
        env = _lp_fast(np.abs(voice_l), 9, 2)
        env = env / (env.max() + 1e-9)
        active = np.clip(env * 5.5, 0, 1)
        active = _lp_fast(active, 3.5, 1)
        target_duck = min(duck_to, music_level * 0.398)  # 10**(-8/20) ~= 0.398 (-8 dB)
        gain = music_level - (music_level - target_duck) * active
        bed_l = bed_l * gain
        bed_r = bed_r * gain

    sfx_l = np.zeros(n)
    sfx_r = np.zeros(n)
    sfx_mode = (sfx_level or "subtle").strip().lower()
    if sfx_mode != "off":
        # Target SFX 3 to 6 dB under voice (-4.5 dB subtle, -3.0 dB punchy relative to voice RMS)
        sfx_scale = (voice_rms * 0.60) if sfx_mode == "subtle" else (voice_rms * 0.72)

        def _place(clip: np.ndarray, t_sec: float, pan_bias: float = 0.0) -> None:
            s = max(0, int(round(t_sec * SR)))
            if s >= n:
                return
            e = min(n, s + len(clip))
            seg = clip[: e - s]
            # Scale clip gently so its RMS matches the calibrated SFX envelope while preserving relative event scaling
            clip_rms = float(np.sqrt(np.mean(clip ** 2))) + 1e-9
            gain_ev = (sfx_scale / clip_rms) * min(1.3, max(0.35, float(np.max(np.abs(clip)))))
            pl = 1.0 - max(0.0, pan_bias) * 0.25
            pr = 1.0 - max(0.0, -pan_bias) * 0.25
            sfx_l[s:e] += seg * gain_ev * pl
            sfx_r[s:e] += seg * gain_ev * pr

        has_hook_ev = any((ev.get("kind") == "hook") for ev in (sfx_events or []))
        if not has_hook_ev:
            opener = hook_accent()
            op_e = min(n, len(opener))
            sfx_l[:op_e] += opener[:op_e] * 0.55
            sfx_r[:op_e] += opener[:op_e] * 0.55

        pitches = (1.0, 1.12, 0.94, 1.18)
        for i, wt in enumerate(whoosh_times):
            w = whoosh(seed=3 + (i % 5), pitch=pitches[i % len(pitches)])
            s = int((wt - 0.23) * SR)
            if s < 0 or s + len(w) >= n:
                continue
            pan_l = 1.0 if i % 2 == 0 else 0.82
            pan_r = 0.82 if i % 2 == 0 else 1.0
            sfx_l[s : s + len(w)] += w * pan_l * 0.55
            sfx_r[s : s + len(w)] += w * pan_r * 0.55

        for idx_ev, ev in enumerate(sfx_events or []):
            kind = str(ev.get("kind", "")).lower()
            t_ev = float(ev.get("t", 0.0))
            pan = 0.2 if idx_ev % 2 == 0 else -0.2
            if kind == "hook":
                _place(sfx_hook_impact(), t_ev, 0.0)
            elif kind == "thud":
                _place(sfx_thud(impact=float(ev.get("impact", 1.0)), seed=7 + idx_ev), t_ev, pan)
            elif kind == "tick":
                _place(sfx_tick(pitch_ratio=float(ev.get("pitch", 1.0))), t_ev, pan * 0.5)
            elif kind == "whoosh":
                _place(whoosh(seed=11 + idx_ev, dur=float(ev.get("dur", 0.42))), t_ev, pan)
            elif kind == "chime":
                _place(sfx_chime(), t_ev, 0.0)
            elif kind == "warning":
                _place(sfx_warning_pulse(), t_ev, 0.0)

    left = voice_l * 1.04 + bed_l + sfx_l
    right = voice_l * 1.04 + bed_r + sfx_r
    peak = max(float(np.max(np.abs(left))), float(np.max(np.abs(right))), 1e-9)
    stereo = np.stack([left / peak * 0.89, right / peak * 0.89], 1).astype(np.float32)

    raw = out_wav.with_suffix(".raw.wav")
    sf.write(raw, stereo, SR)
    # 2-pass linear loudnorm so every Lesson render hits exact -14.0 LUFS and <= -1.0 dBTP
    m1 = measure_loudness(raw)
    if m1 and all(k in m1 for k in ("lufs", "true_peak_dbtp", "lra", "threshold", "offset")):
        af = (
            f"loudnorm=I=-14:TP=-1.0:LRA=9:measured_I={m1['lufs']:.2f}:measured_TP={m1['true_peak_dbtp']:.2f}"
            f":measured_LRA={m1['lra']:.2f}:measured_thresh={m1['threshold']:.2f}:offset={m1['offset']:.2f}:linear=true"
        )
    else:
        af = "loudnorm=I=-14:TP=-1.0:LRA=9"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-i", str(raw), "-af", af, "-ar", str(SR), str(out_wav)],
        check=True,
    )
    raw.unlink(missing_ok=True)
    return out_wav
