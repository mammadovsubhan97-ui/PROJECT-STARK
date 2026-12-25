import os
import subprocess
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

from wake_word import THRESHOLD, WAKE_ACK, HeyJarvisDetector, WakeGate, wake_models_available


def _spoken(text: str) -> bytes:
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "phrase.wav"
        subprocess.run(
            ["say", "-o", str(path), "--file-format=WAVE", "--data-format=LEI16@16000", text],
            check=True,
            capture_output=True,
        )
        with wave.open(str(path)) as handle:
            return handle.readframes(handle.getnframes())


class WakeGateTests(unittest.TestCase):
    def test_threshold_cooldown_and_duplicate_latch(self):
        gate = WakeGate(threshold=0.5, cooldown=2.0)
        self.assertFalse(gate.consider(0.49, 10.0, listening=True, assistant_speaking=False))
        self.assertTrue(gate.consider(0.5, 10.0, listening=True, assistant_speaking=False))
        self.assertFalse(gate.consider(0.99, 10.5, listening=True, assistant_speaking=False))
        gate.reset()
        self.assertFalse(gate.consider(0.99, 11.0, listening=True, assistant_speaking=False))
        self.assertFalse(gate.consider(0.99, 12.0, listening=False, assistant_speaking=False))
        self.assertFalse(gate.consider(0.99, 12.0, listening=True, assistant_speaking=True))
        self.assertTrue(gate.consider(0.99, 12.0, listening=True, assistant_speaking=False))

    def test_acknowledgement_is_the_short_line(self):
        self.assertIn("At your service, sir.", WAKE_ACK)


class DetectorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not wake_models_available():
            raise unittest.SkipTest("Optional Hey Jarvis models are not installed.")

    def test_silence_and_unrelated_speech_do_not_wake(self):
        detector = HeyJarvisDetector()
        silence = np.zeros(16000, dtype=np.int16).tobytes()
        self.assertFalse(detector.feed(silence))
        self.assertFalse(detector.feed(_spoken("Good morning")))

    def test_hey_jarvis_wakes_once_and_her_voice_does_not(self):
        phrase = _spoken("Hey Jarvis")
        detector = HeyJarvisDetector()
        self.assertTrue(detector.feed(phrase))
        self.assertFalse(detector.feed(phrase))
        detector.reset()
        self.assertFalse(detector.feed(phrase, assistant_speaking=True))
        self.assertGreaterEqual(THRESHOLD, 0.5)

    def test_scoring_does_not_store_audio(self):
        with tempfile.TemporaryDirectory() as directory:
            previous = os.getcwd()
            os.chdir(directory)
            try:
                detector = HeyJarvisDetector()
                detector.feed(np.zeros(16000, dtype=np.int16).tobytes())
                self.assertEqual(os.listdir(directory), [])
            finally:
                os.chdir(previous)


class OptionalModelTests(unittest.TestCase):
    def test_missing_models_do_not_wake_or_block_detection_api(self):
        import wake_word

        original = wake_word.resolve_wake_model_dir
        wake_word.resolve_wake_model_dir = lambda: None
        try:
            detector = HeyJarvisDetector()
            self.assertFalse(detector.feed(np.zeros(16000, dtype=np.int16).tobytes()))
            self.assertTrue(detector._failed)
        finally:
            wake_word.resolve_wake_model_dir = original


if __name__ == "__main__":
    unittest.main()
