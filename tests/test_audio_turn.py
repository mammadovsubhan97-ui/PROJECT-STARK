import audioop
import math
import struct
import unittest

from audio_turn import (
    BARGE_IN_RMS,
    INPUT_CHANNELS,
    INPUT_MIME,
    INPUT_SAMPLE_RATE,
    INPUT_SAMPLE_WIDTH,
    PLAYBACK_LEAD_S,
    SILENCE_DURATION_MS,
    PlaybackClock,
    accumulate_user_transcript,
    active_microphone_source,
    launch_audio_route,
    normalize_audio_route,
    microphone_uplink,
    uses_python_audio,
    pcm_levels,
    pcm_rms,
    public_error,
    should_stop_playback,
    capture_format_from_stream,
    to_pcm16_mono_16k,
)


def _tone(rate, seconds, frequency, channels=1, amplitude=8000):
    frames = int(rate * seconds)
    samples = []
    for frame in range(frames):
        value = int(amplitude * math.sin(2 * math.pi * frequency * frame / rate))
        sample = struct.pack("<h", value)
        samples.append(sample * channels)
    return b"".join(samples)


class AudioFormatTests(unittest.TestCase):
    def test_uplink_is_sixteen_kilohertz_mono_pcm(self):
        self.assertEqual(INPUT_SAMPLE_RATE, 16000)
        self.assertEqual(INPUT_SAMPLE_WIDTH, 2)
        self.assertEqual(INPUT_CHANNELS, 1)
        self.assertEqual(INPUT_MIME, "audio/pcm;rate=16000")

    def test_device_audio_is_converted_without_dropping_frames(self):
        stereo = _tone(48000, 0.2, 440, channels=2)
        converted, state = to_pcm16_mono_16k(stereo, 48000, 2)
        self.assertIsNotNone(state)
        expected = int(0.2 * 16000) * 2
        self.assertAlmostEqual(len(converted), expected, delta=INPUT_SAMPLE_WIDTH * 4)
        self.assertGreater(pcm_rms(converted), 0)

    def test_silence_is_forwarded_until_she_is_speaking(self):
        quiet = bytes(320)
        uplink, barge = microphone_uplink(quiet, assistant_playing=False)
        self.assertEqual(uplink, quiet)
        self.assertFalse(barge)

    def test_echo_level_does_not_mute_or_barge_in(self):
        quiet = _tone(16000, 0.02, 200, amplitude=400)
        loud = _tone(16000, 0.02, 200, amplitude=12000)
        self.assertLess(pcm_rms(quiet), BARGE_IN_RMS)
        self.assertGreaterEqual(pcm_rms(loud), BARGE_IN_RMS)
        quiet_uplink, quiet_barge = microphone_uplink(quiet, assistant_playing=True)
        loud_uplink, loud_barge = microphone_uplink(loud, assistant_playing=True)
        self.assertEqual(quiet_uplink, quiet)
        self.assertEqual(loud_uplink, loud)
        self.assertFalse(quiet_barge)
        self.assertFalse(loud_barge)

    def test_playback_stops_only_when_the_model_reports_interruption(self):
        self.assertTrue(should_stop_playback(True))
        self.assertFalse(should_stop_playback(False))

    def test_voice_stays_on_the_python_microphone(self):
        self.assertEqual(active_microphone_source(False, "standard"), "pyaudio")
        self.assertEqual(active_microphone_source(True, "standard"), "pyaudio")
        self.assertTrue(uses_python_audio("standard"))
        self.assertFalse(uses_python_audio(None))
        self.assertFalse(uses_python_audio("unknown"))
        self.assertEqual(normalize_audio_route("headphones"), "macos_voice_processing")

    def test_voice_processing_is_the_default_microphone(self):
        self.assertEqual(normalize_audio_route("macos_voice_processing"), "macos_voice_processing")
        self.assertEqual(normalize_audio_route(None), "macos_voice_processing")
        self.assertFalse(uses_python_audio("macos_voice_processing"))
        self.assertEqual(active_microphone_source(False), "voice_processing")
        self.assertEqual(active_microphone_source(False, "macos_voice_processing"), "voice_processing")
        self.assertEqual(active_microphone_source(True, "macos_voice_processing"), "voice_processing")
        self.assertEqual(launch_audio_route("standard"), "macos_voice_processing")
        self.assertEqual(launch_audio_route("standard", "denied"), "macos_voice_processing")

    def test_display_levels_do_not_require_the_raw_waveform(self):
        tone = _tone(16000, 0.02, 440, amplitude=8000)
        levels = pcm_levels(tone)
        self.assertEqual(len(levels), 64)
        self.assertTrue(any(level > 0 for level in levels))
        self.assertTrue(all(0 <= level <= 255 for level in levels))

    def test_turn_closes_after_a_natural_pause(self):
        self.assertGreaterEqual(SILENCE_DURATION_MS, 500)
        self.assertLessEqual(SILENCE_DURATION_MS, 800)

    def test_playback_clock_keeps_a_short_lead_without_reordering(self):
        clock = PlaybackClock(sample_rate=24000)
        first = b"\x00\x10" * 23040  # 0.96 s, the usual first Gemini chunk
        later = b"\x00\x10" * 960  # 40 ms
        remaining = clock.note_chunk(first, now=10.0)
        self.assertAlmostEqual(remaining, 0.96, places=3)
        self.assertGreater(clock.wait_s(now=10.0), 0.6)
        self.assertEqual(clock.wait_s(now=10.70), 0.0)
        clock.note_chunk(later, now=10.70)
        self.assertGreater(clock.remaining(now=10.70), PLAYBACK_LEAD_S)
        clock.reset()
        self.assertEqual(clock.remaining(now=11.0), 0.0)
        self.assertFalse(clock.playing(now=11.0))

    def test_playback_clock_lengthens_the_lead_after_an_underrun(self):
        clock = PlaybackClock(sample_rate=24000)
        before = clock.lead_s
        clock.note_underrun()
        self.assertGreater(clock.lead_s, before)
        self.assertLessEqual(clock.lead_s, 1.20)


class TranscriptTests(unittest.TestCase):
    def test_growing_english_transcript_replaces_the_partial(self):
        self.assertEqual(accumulate_user_transcript("Hel", "Hello"), "Hello")

    def test_a_language_correction_replaces_instead_of_appending(self):
        heard = accumulate_user_transcript("Guten Tag, wie geht es", "Hello, how are you")
        self.assertEqual(heard, "Hello, how are you")
        self.assertNotIn("Guten", heard)

    def test_pyaudio_stream_without_get_rate_still_queues_the_chunk(self):
        class Stream:
            def get_rate(self):
                raise AttributeError("get_rate")

            def get_channels(self):
                raise AttributeError("get_channels")

        spoken = b"\x00\x10" * 160
        rate, channels = capture_format_from_stream(Stream(), INPUT_SAMPLE_RATE, INPUT_CHANNELS)
        pcm, _state = to_pcm16_mono_16k(spoken, rate, channels)
        uplink, barge_in = microphone_uplink(pcm, assistant_playing=False)
        self.assertEqual(rate, INPUT_SAMPLE_RATE)
        self.assertEqual(channels, INPUT_CHANNELS)
        self.assertEqual(uplink, spoken)
        self.assertFalse(barge_in)
        self.assertGreater(pcm_rms(uplink), 0)

    def test_a_short_chunk_is_appended(self):
        self.assertEqual(accumulate_user_transcript("Hello", " there"), "Hello there")


class LiveSetupTests(unittest.TestCase):
    def test_en_gb_transcription_is_not_sent_to_this_model(self):
        import json
        from types import SimpleNamespace
        from google.genai import types
        from google.genai import _live_converters as conv
        from google.genai._common import convert_to_dict

        config = types.LiveConnectConfig(
            response_modalities=["AUDIO"],
            output_audio_transcription={},
            input_audio_transcription={},
            realtime_input_config=types.RealtimeInputConfig(
                activity_handling="START_OF_ACTIVITY_INTERRUPTS",
                automatic_activity_detection=types.AutomaticActivityDetection(
                    disabled=False,
                    silence_duration_ms=SILENCE_DURATION_MS,
                ),
            ),
        )
        dumped = types.LiveConnectParameters(
            model="models/gemini-2.5-flash-native-audio-preview-12-2025",
            config=config,
        ).model_dump(exclude_none=True)
        converted = conv._LiveConnectParameters_to_mldev(SimpleNamespace(vertexai=False), dumped)
        del converted["config"]
        setup = json.dumps(convert_to_dict(converted)["setup"])
        self.assertNotIn("language_codes", setup)
        self.assertNotIn("languageCodes", setup)
        self.assertIn("silence_duration_ms", setup)
        self.assertIn(str(SILENCE_DURATION_MS), setup)

    def test_microphone_uses_the_compatible_realtime_media_field(self):
        from google.genai import types
        from google.genai import _live_converters as conv
        from google.genai._common import convert_to_dict, encode_unserializable_types
        blob = types.Blob(data=b"\x00\x00", mime_type=INPUT_MIME)
        params = types.LiveSendRealtimeInputParameters(media=blob)
        wire = encode_unserializable_types(convert_to_dict(conv._LiveSendRealtimeInputParameters_to_mldev(params)))
        self.assertIn("mediaChunks", wire)
        self.assertNotIn("audio", wire)
        self.assertEqual(wire["mediaChunks"][0]["mime_type"], "audio/pcm;rate=16000")

    def test_logged_errors_do_not_keep_credentials(self):
        message = public_error(RuntimeError("rejected AIzaSyDUMMYKEY1234567890 Bearer secret-token"))
        self.assertNotIn("AIzaSyDUMMYKEY1234567890", message)
        self.assertNotIn("secret-token", message)
        self.assertIn("[redacted]", message)


if __name__ == "__main__":
    unittest.main()
