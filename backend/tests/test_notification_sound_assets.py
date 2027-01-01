from __future__ import annotations

import math
import struct
import unittest
import wave
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SOUNDS_DIR = REPO_ROOT / "frontend" / "public" / "sounds"
GENERATOR_SCRIPT = REPO_ROOT / "scripts" / "generate_notification_sounds.py"

EXPECTED_SOUNDS = {
    "relay-classic.wav": (0.25, 0.55),
    "relay-soft.wav": (0.35, 0.65),
    "relay-digital.wav": (0.18, 0.45),
}


class NotificationSoundAssetsTest(unittest.TestCase):
    def test_generator_script_exists_and_uses_no_external_downloads(self) -> None:
        self.assertTrue(GENERATOR_SCRIPT.is_file())
        source = GENERATOR_SCRIPT.read_text(encoding="utf-8")
        for forbidden in ("requests", "httpx", "urllib", "http://", "https://"):
            self.assertNotIn(forbidden, source)

    def test_generated_wav_files_have_valid_format_and_safe_signal(self) -> None:
        rms_values: dict[str, float] = {}

        for filename, (min_dur, max_dur) in EXPECTED_SOUNDS.items():
            wav_path = SOUNDS_DIR / filename
            self.assertTrue(wav_path.is_file(), f"Missing WAV file: {wav_path}")
            self.assertLess(
                wav_path.stat().st_size,
                100_000,
                f"WAV asset unexpectedly large: {filename}",
            )

            with wave.open(str(wav_path), "rb") as wf:
                self.assertEqual(wf.getnchannels(), 1)
                self.assertEqual(wf.getsampwidth(), 2)
                self.assertEqual(wf.getframerate(), 44100)
                nframes = wf.getnframes()
                duration = nframes / wf.getframerate()
                self.assertGreaterEqual(duration, min_dur)
                self.assertLessEqual(duration, max_dur)
                raw = wf.readframes(nframes)

            samples = struct.unpack(f"<{nframes}h", raw)
            peak = max(abs(s) for s in samples)
            clipped = sum(1 for s in samples if abs(s) >= 32767)
            rms = math.sqrt(sum(s * s for s in samples) / len(samples)) / 32767.0
            rms_values[filename] = rms

            self.assertEqual(clipped, 0, f"Clipped samples found in {filename}")
            self.assertGreater(peak, 3000, f"Signal too quiet in {filename}")
            self.assertLess(peak, 26000, f"Peak headroom too tight in {filename}")
            self.assertGreater(rms, 0.05)
            # Edge samples should start and finish near zero to avoid clicks.
            self.assertLess(abs(samples[0]), 250)
            self.assertLess(abs(samples[-1]), 250)

        # Loudness across all 3 sounds should be balanced (no sudden jumps).
        max_rms = max(rms_values.values())
        min_rms = min(rms_values.values())
        self.assertLess(max_rms / min_rms, 1.5)


if __name__ == "__main__":
    unittest.main()
