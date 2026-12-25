import unittest

from visual_ocr import editor_box, map_strip, queries_for, text_box
from visual_target import allow_visual


class VisualOcrTests(unittest.TestCase):
    def test_queries_keep_the_phrase_and_the_distinctive_word(self):
        self.assertEqual(queries_for("YouTube Shorts")[0], "youtube shorts")
        self.assertIn("shorts", queries_for("YouTube Shorts"))
        self.assertIn("your channel", queries_for("Your channel"))

    def test_shorts_and_your_channel_prefer_the_control_over_a_sentence(self):
        observations = [
            {"text": "Funny YouTube Shorts compilation", "x": 300, "y": 400, "w": 500, "h": 40},
            {"text": "Shorts", "x": 36, "y": 210, "w": 64, "h": 22},
            {"text": "Your channel", "x": 36, "y": 280, "w": 120, "h": 22},
            {"text": "https://www.youtube.com", "x": 200, "y": 20, "w": 400, "h": 20},
        ]
        shorts = text_box(observations, "YouTube Shorts")
        channel = text_box(observations, "Your channel")
        self.assertEqual(shorts["y"], 210)
        self.assertEqual(channel["y"], 280)
        self.assertTrue(allow_visual("Google Chrome", "click", "control", "document", shorts, "YouTube Shorts"))
        self.assertTrue(allow_visual("Google Chrome", "click", "control", "document", channel, "Your channel"))

    def test_the_editor_is_above_the_shell_and_uses_line_numbers(self):
        observations = [
            {"text": "1", "x": 12, "y": 80, "w": 16, "h": 18},
            {"text": "2", "x": 12, "y": 110, "w": 16, "h": 18},
            {"text": "3", "x": 12, "y": 140, "w": 16, "h": 18},
            {"text": "Shell", "x": 20, "y": 620, "w": 40, "h": 18},
            {"text": ">>>", "x": 20, "y": 660, "w": 30, "h": 18},
        ]
        box = editor_box(observations)
        self.assertIsNotNone(box)
        self.assertLess(box["y"] + box["h"], 620)
        self.assertTrue(allow_visual("Thonny", "type", "editor", "line_numbers", box, "editor"))

    def test_one_line_number_above_the_shell_is_the_editor(self):
        observations = [
            {"text": "1", "x": 19, "y": 118, "w": 8, "h": 16},
            {"text": "Shell", "x": 9, "y": 685, "w": 27, "h": 18},
            {"text": ">>>", "x": 8, "y": 743, "w": 17, "h": 13},
        ]
        box = editor_box(observations)
        self.assertIsNotNone(box)
        self.assertLess(box["y"] + box["h"], 685)
        self.assertTrue(allow_visual("Thonny", "type", "editor", "line_numbers", box, "editor"))

    def test_a_magnified_gutter_digit_maps_back_onto_the_editor(self):
        placed = map_strip(
            {"text": "1", "x": 529, "y": 116, "w": 123, "h": 32},
            0, 100, 80, 400, 2048, 1219,
        )
        self.assertLess(placed["x"], 180)
        self.assertLess(placed["h"], 80)
        observations = [
            placed,
            {"text": "Shell", "x": 9, "y": 683, "w": 41, "h": 18},
        ]
        box = editor_box(observations)
        self.assertIsNotNone(box)
        self.assertLess((box["y"] + box["h"] / 2) / 1000, 0.55)

    def test_the_shell_tab_close_label_still_marks_the_shell(self):
        observations = [
            {"text": "1", "x": 20, "y": 120, "w": 8, "h": 16},
            {"text": "Shell x", "x": 10, "y": 683, "w": 41, "h": 18},
        ]
        box = editor_box(observations)
        self.assertIsNotNone(box)
        self.assertLess(box["y"] + box["h"], 683)

    def test_a_shell_only_window_is_not_an_editor(self):
        observations = [{"text": ">>>", "x": 20, "y": 700, "w": 30, "h": 18}]
        self.assertIsNone(editor_box(observations))


if __name__ == "__main__":
    unittest.main()
