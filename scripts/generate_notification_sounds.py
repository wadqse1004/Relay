#!/usr/bin/env python3
"""Generate original Relay notification WAV assets using Python stdlib only.

Outputs Mono, 16-bit signed PCM, 44,100 Hz WAV files under
`frontend/public/sounds/`:
  - relay-classic.wav (~0.38s): Crisp ascending 3-note chime (default)
  - relay-soft.wav    (~0.50s): Warm, gentle 2-note tone with soft envelope
  - relay-digital.wav (~0.28s): Short, crisp 2-pulse electronic chime

No external audio files, downloads, or third-party dependencies are used.
"""

from __future__ import annotations

import math
import struct
import wave
from pathlib import Path

SAMPLE_RATE = 44100
CHANNELS = 1
SAMPLE_WIDTH_BYTES = 2  # 16-bit signed PCM
MAX_INT16 = 32767
TARGET_PEAK = 0.68
TARGET_RMS = 0.16


def _raised_cosine(progress: float) -> float:
    clamped = max(0.0, min(1.0, progress))
    return 0.5 - 0.5 * math.cos(math.pi * clamped)


def _render_note(
    buffer: list[float],
    *,
    start_sec: float,
    duration_sec: float,
    freq_hz: float,
    amplitude: float,
    attack_sec: float,
    release_sec: float,
    decay_rate: float,
    harmonics: tuple[tuple[float, float], ...],
) -> None:
    start_idx = int(round(start_sec * SAMPLE_RATE))
    length = int(round(duration_sec * SAMPLE_RATE))
    attack_samples = max(1, int(round(attack_sec * SAMPLE_RATE)))
    release_samples = max(1, int(round(release_sec * SAMPLE_RATE)))

    for i in range(length):
        idx = start_idx + i
        if idx < 0 or idx >= len(buffer):
            continue
        t = i / SAMPLE_RATE

        # Smooth attack and release windows prevent click artifacts.
        if i < attack_samples:
            env = _raised_cosine(i / attack_samples)
        elif i >= length - release_samples:
            rem = (length - 1 - i) / release_samples
            env = _raised_cosine(rem)
        else:
            env = 1.0

        env *= math.exp(-decay_rate * t)

        sample = 0.0
        for mult, weight in harmonics:
            sample += weight * math.sin(2.0 * math.pi * (freq_hz * mult) * t)

        buffer[idx] += amplitude * env * sample


def _finalize_samples(raw: list[float]) -> list[int]:
    if not raw:
        return []

    # Remove DC offset so waveform centers strictly around 0.
    mean = sum(raw) / len(raw)
    centered = [x - mean for x in raw]

    # Enforce smooth 4ms fade-in/fade-out at buffer boundaries (zero click).
    edge_samples = min(len(centered) // 4, int(0.004 * SAMPLE_RATE))
    for i in range(edge_samples):
        w = _raised_cosine(i / max(1, edge_samples))
        centered[i] *= w
        centered[-1 - i] *= w

    peak = max(abs(x) for x in centered)
    rms = math.sqrt(sum(x * x for x in centered) / len(centered))
    if peak == 0.0 or rms == 0.0:
        return [0] * len(centered)

    # Match perceived loudness across tones while guaranteeing zero clipping.
    scale_by_rms = TARGET_RMS / rms
    scale_by_peak = TARGET_PEAK / peak
    scale = min(scale_by_rms, scale_by_peak)

    pcm: list[int] = []
    for x in centered:
        scaled = x * scale
        val = int(round(scaled * MAX_INT16))
        val = max(-MAX_INT16 + 1, min(MAX_INT16 - 1, val))
        pcm.append(val)
    return pcm


def synthesize_classic() -> list[int]:
    """Relay Classic: ascending D5 -> F#5 -> A5 chime (~0.38s)."""
    total_sec = 0.38
    buf = [0.0] * int(round(total_sec * SAMPLE_RATE))
    harmonics = ((1.0, 1.0), (2.0, 0.24), (3.0, 0.07))

    _render_note(
        buf,
        start_sec=0.005,
        duration_sec=0.15,
        freq_hz=587.33,  # D5
        amplitude=0.75,
        attack_sec=0.008,
        release_sec=0.04,
        decay_rate=7.5,
        harmonics=harmonics,
    )
    _render_note(
        buf,
        start_sec=0.085,
        duration_sec=0.16,
        freq_hz=739.99,  # F#5
        amplitude=0.82,
        attack_sec=0.008,
        release_sec=0.045,
        decay_rate=7.0,
        harmonics=harmonics,
    )
    _render_note(
        buf,
        start_sec=0.165,
        duration_sec=0.21,
        freq_hz=880.00,  # A5
        amplitude=0.92,
        attack_sec=0.008,
        release_sec=0.065,
        decay_rate=6.2,
        harmonics=harmonics,
    )
    return _finalize_samples(buf)


def synthesize_soft() -> list[int]:
    """Relay Soft: calm office-friendly G4 -> C5 warm interval (~0.50s)."""
    total_sec = 0.50
    buf = [0.0] * int(round(total_sec * SAMPLE_RATE))
    harmonics = ((1.0, 1.0), (2.0, 0.11))

    _render_note(
        buf,
        start_sec=0.01,
        duration_sec=0.27,
        freq_hz=392.00,  # G4
        amplitude=0.80,
        attack_sec=0.035,
        release_sec=0.09,
        decay_rate=4.2,
        harmonics=harmonics,
    )
    _render_note(
        buf,
        start_sec=0.14,
        duration_sec=0.35,
        freq_hz=523.25,  # C5
        amplitude=0.90,
        attack_sec=0.04,
        release_sec=0.12,
        decay_rate=3.8,
        harmonics=harmonics,
    )
    return _finalize_samples(buf)


def synthesize_digital() -> list[int]:
    """Relay Digital: short crisp electronic 2-pulse ping (~0.28s)."""
    total_sec = 0.28
    buf = [0.0] * int(round(total_sec * SAMPLE_RATE))
    harmonics = ((1.0, 1.0), (2.0, 0.30), (3.0, 0.12), (4.0, 0.05))

    _render_note(
        buf,
        start_sec=0.005,
        duration_sec=0.095,
        freq_hz=880.00,  # A5
        amplitude=0.82,
        attack_sec=0.005,
        release_sec=0.025,
        decay_rate=13.0,
        harmonics=harmonics,
    )
    _render_note(
        buf,
        start_sec=0.095,
        duration_sec=0.18,
        freq_hz=1318.51,  # E6
        amplitude=0.90,
        attack_sec=0.005,
        release_sec=0.045,
        decay_rate=10.5,
        harmonics=harmonics,
    )
    return _finalize_samples(buf)


def write_wav(path: Path, samples: list[int]) -> dict[str, float | int | str]:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw_bytes = struct.pack(f"<{len(samples)}h", *samples)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(SAMPLE_WIDTH_BYTES)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(raw_bytes)

    peak = max(abs(s) for s in samples) if samples else 0
    rms = (
        math.sqrt(sum(s * s for s in samples) / len(samples)) / MAX_INT16
        if samples
        else 0.0
    )
    clipped = sum(1 for s in samples if abs(s) >= MAX_INT16)
    return {
        "file": str(path),
        "bytes": path.stat().st_size,
        "duration_sec": round(len(samples) / SAMPLE_RATE, 3),
        "sample_rate": SAMPLE_RATE,
        "channels": CHANNELS,
        "bit_depth": SAMPLE_WIDTH_BYTES * 8,
        "peak_norm": round(peak / MAX_INT16, 4),
        "rms_norm": round(rms, 4),
        "clipped_samples": clipped,
    }


def main() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    out_dir = repo_root / "frontend" / "public" / "sounds"

    specs = [
        ("relay-classic.wav", synthesize_classic),
        ("relay-soft.wav", synthesize_soft),
        ("relay-digital.wav", synthesize_digital),
    ]

    for filename, fn in specs:
        samples = fn()
        info = write_wav(out_dir / filename, samples)
        print(
            f"{filename}: {info['bytes']} bytes, {info['duration_sec']}s, "
            f"{info['sample_rate']}Hz {info['bit_depth']}-bit mono, "
            f"peak={info['peak_norm']}, rms={info['rms_norm']}, "
            f"clipped={info['clipped_samples']}"
        )


if __name__ == "__main__":
    main()
