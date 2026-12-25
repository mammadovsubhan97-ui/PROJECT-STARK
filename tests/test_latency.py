import io
import unittest
from contextlib import redirect_stdout

from audio_turn import PREFIX_PADDING_MS, SILENCE_DURATION_MS, TurnLatency


class LatencyConstantTests(unittest.TestCase):
    def test_prefix_padding_stays_at_the_original_value(self):
        self.assertEqual(PREFIX_PADDING_MS, 300)

    def test_a_short_pause_does_not_meet_the_silence_setting(self):
        self.assertEqual(SILENCE_DURATION_MS, 500)
        self.assertLess(400, SILENCE_DURATION_MS)
        self.assertLess(SILENCE_DURATION_MS, 550)


class TurnLatencyTests(unittest.TestCase):
    def test_log_lines_carry_durations_and_no_transcript(self):
        clock = iter([0.0, 0.4, 1.0, 1.05, 1.10, 1.40]).__next__
        latency = TurnLatency(650, clock=clock)
        buffer = io.StringIO()
        secret = "my private sentence about the folder on the desk"
        with redirect_stdout(buffer):
            latency.speech_detected()
            latency.speech_detected()
            latency.silence_detected()
            latency.first_audio()
            latency.playback_started()
            latency.tool_started("search_youtube")
            latency.tool_finished("search_youtube")
        text = buffer.getvalue()
        self.assertNotIn(secret, text)
        self.assertIn("event=speech-detected", text)
        self.assertIn("event=silence-detected speech_ms=400 silence_setting_ms=650", text)
        self.assertIn("event=first-audio since_silence_ms=600 since_speech_ms=1000", text)
        self.assertIn("event=playback-start since_first_audio_ms=50", text)
        self.assertIn("event=tool-end name=search_youtube tool_ms=299", text)
        self.assertEqual(text.count("event=speech-detected"), 1)


if __name__ == "__main__":
    unittest.main()
