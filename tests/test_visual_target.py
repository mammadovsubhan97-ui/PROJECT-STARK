import unittest

from visual_target import (
    allow_visual,
    aspect_ok,
    bounds_fresh,
    box_ok,
    file_open_panel,
    fit_box,
    map_target,
    open_panel_click_allowed,
    parse_box,
    point_inside,
    sign_visual,
    unexpected_dialog,
    visual_payload,
)


EXTERNAL = {"x": 1920, "y": 25, "w": 1920, "h": 1080, "window": "9", "title": "Thonny"}
BOX = {"x": 100, "y": 80, "w": 400, "h": 300}


class VisualTargetTests(unittest.TestCase):
    def test_mapping_matches_retina_and_external_points(self):
        point = map_target(BOX, EXTERNAL)
        self.assertEqual(point, {"x": 2496.0, "y": 273.4})
        self.assertTrue(point_inside(point, EXTERNAL))
        self.assertFalse(point_inside({"x": 1919, "y": 10}, EXTERNAL))
        self.assertTrue(aspect_ok({"w": 3024, "h": 1964}, {"w": 1512, "h": 982}))
        self.assertFalse(aspect_ok({"w": 1000, "h": 1000}, {"w": 1512, "h": 982}))

    def test_stale_window_and_dialog_are_rejected(self):
        self.assertTrue(bounds_fresh(EXTERNAL, {**EXTERNAL, "y": 30}))
        self.assertFalse(bounds_fresh(EXTERNAL, {**EXTERNAL, "y": 40}))
        self.assertFalse(bounds_fresh(EXTERNAL, {**EXTERNAL, "window": "10"}))
        caret = {**EXTERNAL, "title": "Thonny  -  <untitled>  @  1 : 3"}
        self.assertTrue(bounds_fresh(caret, {**caret, "title": "Thonny  -  <untitled>  @  1 : 15"}))
        self.assertFalse(bounds_fresh(caret, {**caret, "title": "Thonny  -  hello.py  @  1 : 1"}))
        self.assertTrue(unexpected_dialog("Open", "AXSheet", "editor"))
        self.assertFalse(unexpected_dialog("Thonny", "AXWindow", "editor"))
        self.assertTrue(unexpected_dialog("Save", "AXDialog", "document"))
        self.assertFalse(unexpected_dialog("Untitled", "AXWindow", "editor"))
        self.assertTrue(file_open_panel("Open", "AXWindow"))
        self.assertTrue(open_panel_click_allowed("New Document"))
        self.assertFalse(open_panel_click_allowed("Open"))
        self.assertTrue(unexpected_dialog("Save", "AXDialog", "New Document"))

    def test_thonny_editor_requires_a_positive_cue(self):
        self.assertTrue(allow_visual("Thonny", "type", "editor", "line_numbers", BOX, "editor"))
        self.assertTrue(allow_visual("Thonny", "type", "editor", "file_tab", BOX, "editor"))
        self.assertFalse(allow_visual("Thonny", "type", "editor", "", BOX, "editor"))
        self.assertFalse(allow_visual("Thonny", "type", "editor", "prompt", BOX, "editor"))
        lower = {"x": 100, "y": 700, "w": 400, "h": 200}
        self.assertFalse(allow_visual("Thonny", "type", "editor", "line_numbers", lower, "editor"))
        self.assertFalse(allow_visual("Thonny", "type", "shell", "line_numbers", BOX, "editor"))
        self.assertFalse(allow_visual("Thonny", "type", "unknown", "ambiguous", BOX, "editor"))
        self.assertFalse(allow_visual("Google Chrome", "click", "control", "address", BOX, "YouTube search bar"))
        self.assertTrue(allow_visual("TextEdit", "type", "editor", "document", BOX, "editor"))

    def test_gemini_box_shapes_stay_inside_the_image(self):
        live = {"x": 10, "y": 70, "w": 980, "h": 610}
        parsed, rule = parse_box(live)
        self.assertEqual((parsed, rule), (live, "xywh"))
        self.assertTrue(allow_visual("Thonny", "type", "editor", "line_numbers", parsed, "editor"))
        fraction, fraction_rule = parse_box({"x": "0.10", "y": "0.07", "w": "0.40", "h": "0.30"})
        self.assertEqual(fraction_rule, "xywh")
        self.assertEqual(fraction, {"x": 100, "y": 70, "w": 400, "h": 300})
        corners, corner_rule = parse_box({"ymin": 70, "xmin": 10, "ymax": 680, "xmax": 990})
        self.assertEqual((corners, corner_rule), (live, "corners"))
        listed, listed_rule = parse_box({"box_2d": [70, 10, 680, 990]})
        self.assertEqual((listed, listed_rule), (live, "box-list"))
        self.assertIsNone(parse_box({"x": 10, "y": 70})[0])
        self.assertIsNone(parse_box({"x": True, "y": 1, "w": 2, "h": 3})[0])
        pixels, pixel_rule = fit_box({"x": 128, "y": 76, "w": 1024, "h": 381}, 1280, 762)
        self.assertEqual(pixel_rule, "pixels")
        self.assertTrue(box_ok(pixels))
        outside, outside_rule = fit_box({"x": 10, "y": 70, "w": 2000, "h": 10}, 1280, 762)
        self.assertEqual((outside, outside_rule), (None, "outside"))

    def test_signature_matches_electron(self):
        payload = visual_payload("aim", "Thonny", 3, 1, "abc", "editor", "print(1)\n", 100, 80, 400, 300, True, region="editor", cues="line_numbers", source="generated")
        signature = sign_visual(payload, "ab" * 32)
        self.assertEqual(signature, "e77e177e31973a4e53a282b63af463f9dc0cb516ed0b0b3a9172025c270b7ff3")
        changed = dict(payload)
        changed["text"] = "print(2)\n"
        self.assertNotEqual(sign_visual(changed, "ab" * 32), signature)
        moved = dict(payload)
        moved["region"] = "shell"
        self.assertNotEqual(sign_visual(moved, "ab" * 32), signature)


if __name__ == "__main__":
    unittest.main()
