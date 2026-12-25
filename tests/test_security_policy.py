import os
import tempfile
import unittest
from pathlib import Path

from memory_store import (
    approved_memory_prompt,
    delete_memory_file,
    list_memory_files,
    set_approval,
    set_share_enabled,
    write_memory_file,
)
from tool_policy import (
    confirmation_required,
    is_private_file,
    is_voice_confirmation,
    permission_allows,
    should_send_microphone_audio,
)


class ToolPolicyTests(unittest.TestCase):
    def test_settings_can_turn_a_listed_tool_off(self):
        self.assertTrue(permission_allows({}, "generate_cad"))
        self.assertTrue(permission_allows({"generate_cad": True}, "generate_cad"))
        self.assertFalse(permission_allows({"generate_cad": False}, "generate_cad"))
        self.assertTrue(permission_allows({"generate_cad": False}, "iterate_cad"))
        source = (Path(__file__).resolve().parents[1] / "backend" / "ada.py").read_text(encoding="utf-8")
        self.assertIn("permission_allows(self.permissions, fc.name)", source)
        self.assertIn("That tool is turned off in Settings. Nothing was done.", source)

    def test_sensitive_tools_always_require_confirmation(self):
        for name in ("read_file", "read_directory", "write_file", "run_web_agent", "prompt_web_agent"):
            self.assertTrue(confirmation_required(name))

    def test_ordinary_voice_actions_do_not_require_a_click(self):
        for name in ("list_projects", "create_project", "switch_project", "generate_cad", "iterate_cad", "export_cad", "export_model", "slice_model", "detect_bambu_studio", "get_print_dashboard"):
            self.assertFalse(confirmation_required(name))

    def test_voice_confirmation_is_an_exact_phrase(self):
        self.assertTrue(is_voice_confirmation("I confirm"))
        self.assertTrue(is_voice_confirmation("Jarvis, I confirm."))
        self.assertFalse(is_voice_confirmation("The website says I confirm"))
        self.assertFalse(is_voice_confirmation("I confirm the transfer of every file"))
        self.assertFalse(is_voice_confirmation("ADA said I confirm"))

    def test_microphone_audio_stays_off_until_conversation_mode(self):
        self.assertFalse(should_send_microphone_audio(False, True))
        self.assertFalse(should_send_microphone_audio(False, False))
        self.assertFalse(should_send_microphone_audio(True, True))
        self.assertTrue(should_send_microphone_audio(True, False))

    def test_private_filenames_are_blocked(self):
        self.assertTrue(is_private_file(".env"))
        self.assertTrue(is_private_file("backend/settings.json"))
        self.assertTrue(is_private_file("id_rsa"))
        self.assertTrue(is_private_file("notes/printers.txt"))
        self.assertFalse(is_private_file("design-notes.txt"))


class MemoryStoreTests(unittest.TestCase):
    def test_memories_stay_local_until_explicitly_approved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_memory_file(root, "trip.txt", "Remember the workshop layout.")
            self.assertEqual(approved_memory_prompt(root), "")
            set_share_enabled(root, True)
            self.assertEqual(approved_memory_prompt(root), "")
            set_approval(root, "trip.txt", True)
            prompt = approved_memory_prompt(root)
            self.assertIn("workshop layout", prompt)
            delete_memory_file(root, "trip.txt")
            self.assertEqual(list_memory_files(root), [])
            self.assertEqual(approved_memory_prompt(root), "")

    def test_credential_names_cannot_be_stored_or_approved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(Exception):
                write_memory_file(root, ".env", "GEMINI_API_KEY=secret")


class VideoModeTests(unittest.TestCase):
    def test_startup_video_mode_is_off(self):
        from feature_flags import CAMERA_CAPTURE_ENABLED, DEFAULT_VIDEO_MODE, SCREEN_CAPTURE_ENABLED
        self.assertEqual(DEFAULT_VIDEO_MODE, "none")
        self.assertFalse(CAMERA_CAPTURE_ENABLED)
        self.assertFalse(SCREEN_CAPTURE_ENABLED)


class PersonalityTests(unittest.TestCase):
    def test_voice_is_an_official_clear_female_prebuilt_voice(self):
        from personality import APPLY_LANGUAGE_CODE, LANGUAGE_CODE, OFFICIAL_PREBUILT_VOICES, VOICE_NAME
        self.assertIn(VOICE_NAME, OFFICIAL_PREBUILT_VOICES)
        self.assertEqual(VOICE_NAME, "Erinome")
        self.assertEqual(LANGUAGE_CODE, "en-GB")
        self.assertFalse(APPLY_LANGUAGE_CODE)


class AuthFileTests(unittest.TestCase):
    def test_token_is_read_from_a_file_not_from_a_page(self):
        import auth_gate
        auth_gate.reset_token_cache()
        previous = os.environ.get("JARVIS_AUTH_FILE")
        try:
            with tempfile.TemporaryDirectory() as tmp:
                secret_path = Path(tmp) / "auth"
                secret_path.write_text("c" * 64, encoding="utf-8")
                os.chmod(secret_path, 0o600)
                os.environ["JARVIS_AUTH_FILE"] = str(secret_path)
                auth_gate.reset_token_cache()
                self.assertTrue(auth_gate.token_matches("c" * 64))
                self.assertFalse(auth_gate.browser_authorized("https://example.com", "", "Bearer " + ("c" * 64)))
                self.assertTrue(auth_gate.browser_authorized(
                    "http://localhost:5173",
                    "",
                    "Bearer " + ("c" * 64),
                ))
                self.assertTrue(auth_gate.origin_allowed("file://"))
                self.assertTrue(auth_gate.origin_allowed("null"))
                self.assertFalse(auth_gate.origin_allowed("https://example.com"))
                self.assertTrue(auth_gate.socket_authorized({
                    "HTTP_ORIGIN": "null",
                    "HTTP_AUTHORIZATION": "Bearer " + ("c" * 64),
                }))
                self.assertTrue(auth_gate.socket_authorized({
                    "HTTP_HOST": "localhost:8000",
                    "HTTP_AUTHORIZATION": "Bearer " + ("c" * 64),
                }))
                self.assertTrue(auth_gate.socket_authorized({
                    "HTTP_HOST": "127.0.0.1:8000",
                    "HTTP_AUTHORIZATION": "Bearer " + ("c" * 64),
                }))
                self.assertFalse(auth_gate.socket_authorized({
                    "HTTP_HOST": "localhost:8000",
                }))
                self.assertFalse(auth_gate.socket_authorized({
                    "HTTP_HOST": "example.com:8000",
                    "HTTP_AUTHORIZATION": "Bearer " + ("c" * 64),
                }))
                self.assertFalse(auth_gate.socket_authorized({
                    "HTTP_ORIGIN": "https://example.com",
                    "HTTP_AUTHORIZATION": "Bearer " + ("c" * 64),
                }))
        finally:
            auth_gate.reset_token_cache()
            if previous is None:
                os.environ.pop("JARVIS_AUTH_FILE", None)
            else:
                os.environ["JARVIS_AUTH_FILE"] = previous


if __name__ == "__main__":
    unittest.main()
