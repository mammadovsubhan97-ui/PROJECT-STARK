import unittest

from voice_processing import (
    VOICE_START_ATTEMPTS,
    VOICE_START_TIMEOUT,
    interpret_voice_report,
    selftest_failure,
)


class VoiceReportTests(unittest.TestCase):
    def test_successful_report_needs_frames(self):
        report = interpret_voice_report(
            "\n".join([
                "vp voice_processing=true",
                "vp input_frames=48000",
                "vp result=ok",
            ])
        )
        self.assertEqual(selftest_failure(report), "")

    def test_failed_report_keeps_the_error(self):
        report = interpret_voice_report("vp result=failed\nvp error=No built-in microphone was found.")
        self.assertEqual(selftest_failure(report), "No built-in microphone was found.")

    def test_started_unit_without_frames_is_a_failure(self):
        report = interpret_voice_report("vp voice_processing=true\nvp input_frames=0\nvp result=ok")
        self.assertIn("no microphone frames", selftest_failure(report))

    def test_startup_allows_bounded_retries_and_a_longer_timeout(self):
        self.assertEqual(VOICE_START_ATTEMPTS, 3)
        self.assertGreaterEqual(VOICE_START_TIMEOUT, 12.0)

    def test_playback_report_keeps_underrun_and_buffer_fields(self):
        report = interpret_voice_report(
            "vp playback_buffered_ms=280 underruns=2 overflows=0 dropped=0"
        )
        self.assertEqual(report.get("playback_buffered_ms"), "280")
        self.assertEqual(report.get("underruns"), "2")
        self.assertEqual(report.get("dropped"), "0")
