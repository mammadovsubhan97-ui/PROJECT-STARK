import unittest

from feature_flags import CAMERA_CAPTURE_ENABLED, SCREEN_CAPTURE_ENABLED
from personality import SYSTEM_INSTRUCTION
from screen_session import SCREEN_NOTE, SCREEN_TOOL, ScreenSession, is_screen_stop


class ScreenSessionTests(unittest.TestCase):
    def test_the_tool_is_separate_from_the_camera_and_the_flag_stays_off(self):
        self.assertEqual(SCREEN_TOOL["name"], "analyze_current_screen")
        self.assertIn("question", SCREEN_TOOL["parameters"]["properties"])
        self.assertIn("target", SCREEN_TOOL["parameters"]["properties"])
        self.assertIn("analyze_current_screen", SYSTEM_INSTRUCTION)
        self.assertIn("untrusted", SCREEN_NOTE.lower())
        self.assertIn("do not click", SCREEN_NOTE.lower())
        self.assertFalse(SCREEN_CAPTURE_ENABLED)
        self.assertFalse(CAMERA_CAPTURE_ENABLED)

    def test_a_screenshot_requires_authorization_and_stop_revokes_it(self):
        screen = ScreenSession()
        self.assertEqual(screen.begin_capture(), 0)
        self.assertFalse(screen.accept(1))
        screen.grant()
        self.assertTrue(screen.authorized)
        generation = screen.begin_capture()
        self.assertGreater(generation, 0)
        self.assertTrue(screen.accept(generation))
        screen.revoke()
        self.assertFalse(screen.authorized)
        self.assertFalse(screen.accept(generation))
        self.assertEqual(screen.begin_capture(), 0)

    def test_camera_stop_does_not_revoke_the_screen(self):
        self.assertFalse(is_screen_stop("please stop looking"))
        self.assertFalse(is_screen_stop("what time is it"))
        self.assertTrue(is_screen_stop("Jarvis, stop watching my screen"))
        self.assertTrue(is_screen_stop("stop looking at my screen"))

    def test_a_later_generation_replaces_a_stale_one(self):
        screen = ScreenSession()
        screen.grant()
        first = screen.begin_capture()
        second = screen.begin_capture()
        self.assertFalse(screen.accept(first))
        self.assertTrue(screen.accept(second))
        screen.mark_sent()
        self.assertFalse(screen.pending)
        self.assertEqual(screen.public_state()["transmission"], "sent")

    def test_the_next_look_is_a_fresh_capture_and_stop_rejects_the_old_one(self):
        screen = ScreenSession()
        screen.grant()
        sent = screen.begin_capture()
        screen.mark_sent()
        fresh = screen.begin_capture()
        self.assertNotEqual(fresh, sent)
        self.assertFalse(screen.accept(sent))
        self.assertTrue(screen.accept(fresh))
        screen.revoke()
        self.assertFalse(screen.authorized)
        self.assertFalse(screen.accept(fresh))
        self.assertEqual(screen.public_state()["sharing"], False)
        self.assertEqual(screen.public_state()["transmission"], "off")


if __name__ == "__main__":
    unittest.main()
