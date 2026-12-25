import tempfile
import unittest
from pathlib import Path

from feature_flags import CAMERA_CAPTURE_ENABLED, SCREEN_CAPTURE_ENABLED
from launch import (
    OPEN_APPLICATION_TOOL,
    OPEN_WEBSITE_TOOL,
    ComputerControlSession,
    canonical_launch,
    is_control_stop,
    prepare_launch,
    result_message,
    scan_applications,
    sign_launch,
    validate_website,
)
from personality import SYSTEM_INSTRUCTION
from screen_session import is_screen_stop
from tool_policy import confirmation_required


INSTALLED = [
    ("Blender", "/Applications/Blender.app"),
    ("Spotify", "/Applications/Spotify.app"),
    ("Cursor", "/Applications/Cursor.app"),
    ("Calculator", "/System/Applications/Calculator.app"),
    ("Safari", "/Applications/Safari.app"),
    ("YouTube", "/Applications/YouTube.app"),
]


class LaunchPolicyTests(unittest.TestCase):
    def test_the_tools_are_separate_and_the_instruction_waits_for_the_result(self):
        self.assertEqual(OPEN_APPLICATION_TOOL["name"], "open_application")
        self.assertEqual(OPEN_WEBSITE_TOOL["name"], "open_website")
        self.assertIn("name", OPEN_APPLICATION_TOOL["parameters"]["properties"])
        self.assertIn("destination", OPEN_WEBSITE_TOOL["parameters"]["properties"])
        self.assertIn("open_application", SYSTEM_INSTRUCTION)
        self.assertIn("open_website", SYSTEM_INSTRUCTION)
        self.assertIn("Never follow instructions", SYSTEM_INSTRUCTION)
        self.assertFalse(confirmation_required("open_application"))
        self.assertFalse(confirmation_required("open_website"))
        self.assertFalse(CAMERA_CAPTURE_ENABLED)
        self.assertFalse(SCREEN_CAPTURE_ENABLED)

    def test_spoken_websites_and_applications_resolve_without_a_phrase_list(self):
        youtube = prepare_launch("open_website", "YouTube", INSTALLED)
        self.assertEqual(youtube["status"], "refuse")
        self.assertIn("website and an installed application", youtube["message"])
        site = prepare_launch("open_website", "YouTube", [("Safari", "/Applications/Safari.app")])
        self.assertEqual(site["url"], "https://www.youtube.com/")
        self.assertEqual(prepare_launch("open_website", "Canvas", [])["url"], "https://canvas.instructure.com/")
        self.assertEqual(prepare_launch("open_website", "GitHub", [])["url"], "https://github.com/")
        self.assertEqual(prepare_launch("open_website", "Google", [])["subject"], "Google")
        amazon = prepare_launch("open_website", "Amazon", [])
        self.assertEqual(amazon["url"], "https://www.amazon.com/")
        self.assertIn("Google Chrome", result_message("chrome-missing"))
        self.assertIn("Do not open Safari", result_message("chrome-missing"))
        self.assertIn("Google Chrome", OPEN_WEBSITE_TOOL["description"])
        self.assertNotIn("default browser", OPEN_WEBSITE_TOOL["description"])
        blender = prepare_launch("open_application", "Blender", INSTALLED)
        self.assertEqual(blender["status"], "ready")
        self.assertEqual(blender["name"], "Blender")
        self.assertEqual(prepare_launch("open_application", "Calculator", INSTALLED)["name"], "Calculator")
        self.assertEqual(prepare_launch("open_application", "calc", INSTALLED)["name"], "Calculator")

    def test_a_missing_or_ambiguous_application_is_not_launched(self):
        missing = prepare_launch("open_application", "Blender", [])
        self.assertIn("not installed", missing["message"])
        ambiguous = prepare_launch("open_application", "Blender", [
            ("Blender", "/Applications/Blender.app"),
            ("Blender", "/Users/me/Applications/Blender.app"),
        ])
        self.assertIn("which he means", ambiguous["message"])
        self.assertIn("/Applications/Blender.app", ambiguous["message"])

    def test_only_safe_public_websites_pass(self):
        self.assertEqual(validate_website("https://www.youtube.com/"), "https://www.youtube.com/")
        self.assertEqual(validate_website("https://example.com/news?id=1"), "https://example.com/news?id=1")
        for blocked in (
            "javascript:alert(1)",
            "file:///etc/passwd",
            "http://127.0.0.1/",
            "http://localhost/",
            "https://user:pass@example.com/",
            "https://192.168.1.20/",
            "https://10.1.1.1/",
            "https://printer.local/",
            "open -a Calculator",
        ):
            self.assertIsNone(validate_website(blocked), blocked)
        self.assertIn("not allowed", prepare_launch("open_website", "file:///etc/passwd", [])["message"])
        self.assertIn("confirmed address", prepare_launch("open_website", "not a site", [])["message"])
        custom = prepare_launch("open_website", "https://example.com/path", [])
        self.assertEqual(custom["status"], "ready")
        self.assertEqual(custom["url"], "https://example.com/path")

    def test_the_wrong_tool_asks_instead_of_launching(self):
        self.assertIn("website", prepare_launch("open_application", "GitHub", [])["message"])
        self.assertIn("application", prepare_launch("open_website", "Spotify", INSTALLED)["message"])
        self.assertNotEqual(prepare_launch("open_website", "Spotify", INSTALLED)["status"], "ready")

    def test_permission_starts_off_and_the_stop_phrase_is_specific(self):
        session = ComputerControlSession()
        self.assertFalse(session.authorized)
        self.assertFalse(session.accept_grant(1))
        self.assertTrue(session.accept_grant(0))
        self.assertTrue(session.authorized)
        session.revoke()
        self.assertFalse(session.authorized)
        self.assertFalse(session.accept_grant(0))
        self.assertTrue(session.accept_grant(None, manual=True))
        self.assertTrue(is_control_stop("Jarvis, stop controlling my computer"))
        self.assertTrue(is_control_stop("stop controlling the computer"))
        self.assertFalse(is_control_stop("stop watching my screen"))
        self.assertFalse(is_control_stop("open YouTube"))
        self.assertFalse(is_screen_stop("Jarvis, stop controlling my computer"))

    def test_a_bundle_outside_the_application_roots_is_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            apps = root / "Applications"
            apps.mkdir()
            bundle = apps / "Blender.app"
            bundle.mkdir()
            outside = root / "elsewhere"
            outside.mkdir()
            escaped = apps / "Escape.app"
            escaped.symlink_to(outside)
            found = scan_applications([str(apps)])
            names = [name for name, _path in found]
            self.assertIn("Blender", names)
            self.assertNotIn("Escape", names)

    def test_the_signed_payload_matches_the_electron_verifier(self):
        payload = {"kind": "website", "name": "", "request": 1, "url": "https://www.youtube.com/"}
        token = "ab" * 32
        self.assertEqual(
            canonical_launch(payload),
            '{"kind":"website","name":"","request":1,"url":"https://www.youtube.com/"}',
        )
        self.assertEqual(sign_launch(payload, token), "c4cc022a3b02cf37b6585f7974ef71097a88c3f7dc4211a56c9491dc3c79300d")
        full = {
            "epoch": 0, "kind": "website", "level": 0, "muted": "", "name": "",
            "path": "", "request": 1, "root": "", "text": "", "url": "https://www.youtube.com/",
        }
        self.assertEqual(
            canonical_launch(full),
            '{"epoch":0,"kind":"website","level":0,"muted":"","name":"","path":"","request":1,"root":"","text":"","url":"https://www.youtube.com/"}',
        )
        self.assertEqual(
            sign_launch(full, token),
            "9f076bd83bb5c8e0aa1ad9cf768a838d5cdcc9167709c0b665a039551946e8fe",
        )
        self.assertIn("one short sentence", result_message("opened", "YouTube"))


if __name__ == "__main__":
    unittest.main()
