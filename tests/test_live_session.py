import unittest
from pathlib import Path

from live_session import is_internal_live_error, restore_notice


class LiveSessionTests(unittest.TestCase):
    def test_a_1011_close_is_an_internal_live_error(self):
        error = RuntimeError("received 1011 (internal error) from the live session")
        self.assertTrue(is_internal_live_error(error))
        coded = RuntimeError("closed")
        coded.code = 1011
        self.assertTrue(is_internal_live_error(coded))
        grouped = ExceptionGroup("session", [RuntimeError("keepalive ping timeout"), error])
        self.assertTrue(is_internal_live_error(grouped))
        self.assertFalse(is_internal_live_error(RuntimeError("API key missing")))

    def test_restore_notice_does_not_replay_a_sensitive_command(self):
        notice = restore_notice("default")
        self.assertIn("restored", notice.lower())
        self.assertIn("Do not repeat the previous tool call", notice)
        self.assertIn("print", notice)
        self.assertNotIn("start_print", notice)
        self.assertNotIn("click_element", notice)

    def test_reconnect_keeps_the_existing_model_and_voice(self):
        source = (Path(__file__).resolve().parents[1] / "backend" / "ada.py").read_text(encoding="utf-8")
        self.assertIn('MODEL = "models/gemini-2.5-flash-native-audio-preview-12-2025"', source)
        self.assertIn("voice_name=VOICE_NAME", source)
        self.assertIn("is_internal_live_error", source)
        self.assertIn("restore_notice", source)
        self.assertIn('self._report_session("reconnecting", "1011")', source)
        personality = (Path(__file__).resolve().parents[1] / "backend" / "personality.py").read_text(encoding="utf-8")
        self.assertIn('VOICE_NAME = "Erinome"', personality)


if __name__ == "__main__":
    unittest.main()
