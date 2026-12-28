#!/usr/bin/env python3
"""Generate crisp, tactile marshmallow-plush & rising celesta WAV sound effects."""

from __future__ import annotations

import math
import wave
from pathlib import Path

import numpy as np

SR = 44100


def save_wav(path: Path, samples: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    peak = float(np.max(np.abs(samples))) if len(samples) else 1.0
    if peak > 0.90:
        samples = samples * (0.90 / peak)
    pcm = np.clip(samples * 32767.0, -32768, 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


def celesta_note(freq: float, dur: float, gain: float = 0.42, attack: float = 0.005) -> np.ndarray:
    """Warm sparkling celesta / music-box bell with crisp transient."""
    n = int(SR * dur)
    t = np.linspace(0.0, dur, n, endpoint=False, dtype=np.float64)
    env = np.minimum(1.0, t / max(1e-4, attack)) * np.exp(-t * (5.0 / max(0.14, dur)))
    fade = min(n, int(SR * 0.014))
    env[-fade:] *= np.linspace(1.0, 0.0, fade)
    sig = (
        1.00 * np.sin(2.0 * math.pi * freq * t)
        + 0.30 * np.sin(2.0 * math.pi * (2.0 * freq) * t) * np.exp(-t * 8.5)
        + 0.11 * np.sin(2.0 * math.pi * (3.0 * freq) * t) * np.exp(-t * 14.0)
    )
    return sig * env * gain


def plush_pop(f_start: float, f_end: float, dur: float, gain: float = 0.48, snap: float = 0.12) -> np.ndarray:
    """Tactile bouncy marshmallow-plush pop with subtle soft click transient."""
    n = int(SR * dur)
    t = np.linspace(0.0, dur, n, endpoint=False, dtype=np.float64)
    freqs = f_start + (f_end - f_start) * (1.0 - np.exp(-t * 28.0))
    phase = 2.0 * math.pi * np.cumsum(freqs) / SR
    env = np.minimum(1.0, t / 0.0035) * np.exp(-t * (13.0 / max(0.06, dur)))
    fade = min(n, int(SR * 0.010))
    env[-fade:] *= np.linspace(1.0, 0.0, fade)
    body = np.sin(phase) * env * gain
    # Tiny crisp wood-bubble tactile transient (first 12ms)
    snap_env = np.exp(-t * 220.0)
    transient = np.sin(2.0 * math.pi * (f_end * 2.2) * t) * snap_env * snap
    return body + transient


def mix_at(canvas: np.ndarray, clip: np.ndarray, start_sec: float) -> None:
    s = int(round(start_sec * SR))
    e = min(len(canvas), s + len(clip))
    if e > s:
        canvas[s:e] += clip[: e - s]


def build_all(out_dir: Path) -> None:
    # 0. plush-down.wav: ultra-short muted soft press-in "puf" on mouse-down
    buf = np.zeros(int(SR * 0.075), dtype=np.float64)
    mix_at(buf, plush_pop(260, 170, 0.065, gain=0.28, snap=0.05), 0.0)
    save_wav(out_dir / "plush-down.wav", buf)

    # 1. poke-smug.wav: snappy plush pop + mischievous rising chime (E5 -> B5)
    buf = np.zeros(int(SR * 0.42), dtype=np.float64)
    mix_at(buf, plush_pop(250, 440, 0.095, gain=0.44, snap=0.14), 0.0)
    mix_at(buf, celesta_note(659.25, 0.22, 0.34), 0.012)
    mix_at(buf, celesta_note(987.77, 0.28, 0.32), 0.095)
    save_wav(out_dir / "poke-smug.wav", buf)

    # 2. poke-pout.wav: plump juicy double-squish "boing-mmp"
    buf = np.zeros(int(SR * 0.34), dtype=np.float64)
    mix_at(buf, plush_pop(460, 215, 0.14, gain=0.52, snap=0.15), 0.0)
    mix_at(buf, plush_pop(330, 190, 0.14, gain=0.34, snap=0.08), 0.105)
    save_wav(out_dir / "poke-pout.wav", buf)

    # 3. poke-shy.wav: soft pop + delicate music-box bloom (G5 -> A5 -> D6)
    buf = np.zeros(int(SR * 0.50), dtype=np.float64)
    mix_at(buf, plush_pop(300, 460, 0.085, gain=0.38, snap=0.12), 0.0)
    mix_at(buf, celesta_note(783.99, 0.20, 0.30), 0.01)
    mix_at(buf, celesta_note(880.00, 0.22, 0.30), 0.085)
    mix_at(buf, celesta_note(1174.66, 0.30, 0.28), 0.165)
    save_wav(out_dir / "poke-shy.wav", buf)

    # 4. poke-happy.wav: bouncy plush pop + sparkling joyful arpeggio (C5 -> E5 -> G5 -> C6)
    buf = np.zeros(int(SR * 0.52), dtype=np.float64)
    mix_at(buf, plush_pop(260, 540, 0.10, gain=0.46, snap=0.16), 0.0)
    for idx, f in enumerate((523.25, 659.25, 783.99, 1046.50)):
        mix_at(buf, celesta_note(f, 0.25, 0.28), 0.015 + idx * 0.062)
    save_wav(out_dir / "poke-happy.wav", buf)

    # 5. Rising musical combo steps (clicks #2 and #3 build juicy anticipation toward eyeroll!)
    buf2 = np.zeros(int(SR * 0.24), dtype=np.float64)
    mix_at(buf2, plush_pop(320, 560, 0.09, gain=0.48, snap=0.18), 0.0)
    mix_at(buf2, celesta_note(1046.50, 0.18, 0.34), 0.008)  # C6
    save_wav(out_dir / "combo-2.wav", buf2)

    buf3 = np.zeros(int(SR * 0.26), dtype=np.float64)
    mix_at(buf3, plush_pop(380, 660, 0.09, gain=0.52, snap=0.20), 0.0)
    mix_at(buf3, celesta_note(1174.66, 0.16, 0.36), 0.006)  # D6
    mix_at(buf3, celesta_note(1318.51, 0.19, 0.30), 0.055)  # E6
    save_wav(out_dir / "combo-3.wav", buf3)

    # 6. poke-eyeroll.wav: punchy comic double-drop ("bonk-womp!") + velvety bristle swish
    buf = np.zeros(int(SR * 0.50), dtype=np.float64)
    mix_at(buf, plush_pop(440, 290, 0.12, gain=0.52, snap=0.22), 0.0)
    mix_at(buf, celesta_note(493.88, 0.13, 0.28), 0.0)
    mix_at(buf, plush_pop(310, 150, 0.26, gain=0.56, snap=0.14), 0.125)
    mix_at(buf, celesta_note(311.13, 0.24, 0.26), 0.13)
    rng = np.random.default_rng(42)
    n_rustle = int(SR * 0.17)
    t_r = np.linspace(0.0, 0.17, n_rustle, endpoint=False)
    soft_noise = np.convolve(rng.normal(0.0, 1.0, n_rustle), np.ones(14) / 14.0, mode="same")
    mix_at(buf, soft_noise * np.sin(math.pi * (t_r / 0.17)) * 0.085, 0.16)
    save_wav(out_dir / "poke-eyeroll.wav", buf)

    # 7. ui-switch.wav: crisp cozy felt click + subtle magic shimmer
    buf = np.zeros(int(SR * 0.18), dtype=np.float64)
    mix_at(buf, plush_pop(500, 720, 0.06, gain=0.34, snap=0.12), 0.0)
    mix_at(buf, celesta_note(1174.66, 0.13, 0.18), 0.015)
    save_wav(out_dir / "ui-switch.wav", buf)

    # 8. Death Stranding inspired plush-celesta rising like scale (16 steps, C5 -> C6, warm & never harsh)
    # Pentatonic/diatonic pleasant rise capping smoothly at C6 (1046.5 Hz)
    like_freqs = [
        523.25, 554.37, 587.33, 622.25,
        659.25, 698.46, 739.99, 783.99,
        830.61, 880.00, 932.33, 987.77,
        1016.0, 1046.5, 1046.5, 1046.5,
    ]
    for step_idx, base_f in enumerate(like_freqs):
        # Short crisp ~95ms bubble-bell ping with soft harmonic shimmer
        dur = 0.098
        buf = np.zeros(int(SR * dur), dtype=np.float64)
        pop_lo = 290.0 + step_idx * 14.0
        pop_hi = min(690.0, 420.0 + step_idx * 18.0)
        mix_at(buf, plush_pop(pop_lo, pop_hi, 0.052, gain=0.32, snap=0.09), 0.0)
        # Warm fundamental + gentle octave shimmer, attenuated at higher steps to avoid ear fatigue
        bell_gain = 0.34 - min(0.08, step_idx * 0.005)
        mix_at(buf, celesta_note(base_f, 0.090, gain=bell_gain, attack=0.003), 0.004)
        save_wav(out_dir / f"like-step-{step_idx:02d}.wav", buf)

    # 9. like-finish.wav: warm champagne-gold settlement chord chime (G5 -> B5 -> D6)
    buf = np.zeros(int(SR * 0.48), dtype=np.float64)
    mix_at(buf, celesta_note(783.99, 0.24, 0.28), 0.0)
    mix_at(buf, celesta_note(987.77, 0.28, 0.26), 0.055)
    mix_at(buf, celesta_note(1174.66, 0.34, 0.24), 0.115)
    save_wav(out_dir / "like-finish.wav", buf)

    # 10. like-return.wav: gentle cozy two-note companion return-like bell (E5 -> A5)
    buf = np.zeros(int(SR * 0.38), dtype=np.float64)
    mix_at(buf, celesta_note(659.25, 0.18, 0.22), 0.0)
    mix_at(buf, celesta_note(880.00, 0.26, 0.22), 0.085)
    save_wav(out_dir / "like-return.wav", buf)

    # 11. entrance-magic.wav: sparkling 5-note starlight summoning arpeggio for Star-5 Chibi arrival
    buf = np.zeros(int(SR * 0.90), dtype=np.float64)
    mix_at(buf, plush_pop(280, 560, 0.11, gain=0.38, snap=0.14), 0.0)
    for idx, (f, g) in enumerate((
        (523.25, 0.26),   # C5
        (659.25, 0.27),   # E5
        (783.99, 0.28),   # G5
        (987.77, 0.27),   # B5
        (1318.51, 0.30),  # E6
    )):
        mix_at(buf, celesta_note(f, 0.36, g, attack=0.004), 0.025 + idx * 0.082)
    mix_at(buf, celesta_note(1046.50, 0.42, 0.22, attack=0.008), 0.36)
    save_wav(out_dir / "entrance-magic.wav", buf)

    for p in sorted(out_dir.glob("*.wav")):
        print(f"  -> {p.name}: {p.stat().st_size / 1024:.1f} KiB")


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    build_all(root / "assets" / "sounds")
