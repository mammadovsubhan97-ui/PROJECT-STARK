import base64
import io
import tempfile
import unittest
from pathlib import Path

import PIL.Image

from feature_flags import CAMERA_CAPTURE_ENABLED, SCREEN_CAPTURE_ENABLED
from audio_turn import accumulate_user_transcript
from personality import SYSTEM_INSTRUCTION
from vision_session import (
    CAMERA_TOOL,
    REUSE_FRAME,
    VISION_TIMEOUT_SECONDS,
    CameraDelivery,
    OutputGate,
    VisionSession,
    camera_tool_allowed,
    decode_camera_jpeg,
    keeps_pending_look,
    route_transcript,
    same_look,
)

SPOKEN = "Hey, right now I am holding something. Can you tell me what's that?"


class VisionCommandTests(unittest.TestCase):
    def setUp(self):
        self.vision = VisionSession()
        self.vision.grant()

    def test_natural_look_and_stop_phrases(self):
        self.assertEqual(self.vision.interpret("Jarvis, could you take a look at this?")["action"], "capture")
        self.vision.stop()
        self.vision.grant()
        self.assertEqual(self.vision.interpret("what am I holding?")["action"], "capture")
        self.assertEqual(self.vision.interpret("please stop looking")["action"], "stop")
        reading = self.vision.interpret("can you read my homework?")
        self.assertEqual(reading["action"], "capture")
        self.assertEqual(reading["detail"], "document")

    def test_follow_up_reuses_the_frame_and_a_different_object_captures_again(self):
        self.vision.looking = True
        self.vision.frame_sent = True
        follow = self.vision.interpret("what colour is it?", new_utterance=True)
        self.assertEqual(follow["action"], "reuse")
        self.assertEqual(follow["note"], REUSE_FRAME)
        other = self.vision.interpret("look at the other thing", new_utterance=True)
        self.assertEqual(other["action"], "capture")
        self.assertEqual(other["cause"], "different")

    def test_a_visual_question_without_permission_does_not_open_the_camera(self):
        closed = VisionSession()
        decision = closed.interpret("what colour is it?")
        self.assertEqual(decision["action"], "authorize")
        self.assertFalse(closed.looking)
        self.assertEqual(decision["note"], "")

    def test_the_spoken_holding_question_requests_a_frame(self):
        decision = self.vision.interpret(SPOKEN, new_utterance=True)
        self.assertEqual(decision["action"], "capture")
        growing = VisionSession()
        growing.grant()
        self.assertEqual(growing.interpret("Hey, right now", new_utterance=True)["action"], "ignore")
        self.assertEqual(growing.interpret(SPOKEN)["action"], "capture")

    def test_a_camera_jpeg_is_accepted_and_other_payloads_are_refused(self):
        image = PIL.Image.new("RGB", (32, 24), (10, 20, 30))
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=70)
        jpeg = buffer.getvalue()
        encoded = base64.b64encode(jpeg).decode("ascii")
        self.assertEqual(decode_camera_jpeg(encoded), jpeg)
        self.assertEqual(decode_camera_jpeg(jpeg + b"\x00" * 32), jpeg + b"\x00" * 32)
        self.assertIsNone(decode_camera_jpeg({}))
        self.assertIsNone(decode_camera_jpeg(b"not a jpeg"))
        self.assertIsNone(decode_camera_jpeg("hello"))

    def test_showing_now_asks_for_a_fresh_frame_and_a_follow_up_does_not(self):
        phrase = "Can you see what I am holding right now?"
        self.assertEqual(self.vision.interpret(phrase, new_utterance=True)["action"], "capture")
        self.vision.begin_capture()
        self.vision.mark_sent()
        showing = self.vision.interpret("What am I showing right now?", new_utterance=True)
        self.assertEqual(showing["action"], "capture")
        colour = self.vision.interpret("what colour is it?", new_utterance=True)
        self.assertEqual(colour["action"], "reuse")
        self.assertEqual(self.vision.interpret("Hello, can you hear me?", new_utterance=True)["action"], "ignore")

    def test_ordinary_questions_are_not_visual_with_the_camera_either_way(self):
        for phrase in ("Hello, can you hear me?", "Are you here?"):
            closed = VisionSession().interpret(phrase, new_utterance=True)
            self.assertEqual(closed["action"], "ignore", phrase)
            opened = VisionSession()
            opened.grant()
            self.assertEqual(opened.interpret(phrase, new_utterance=True)["action"], "ignore", phrase)

    def test_a_visual_hold_survives_the_turn_and_ends_when_the_frame_is_sent(self):
        gate = OutputGate()
        self.assertTrue(gate.allow())
        gate.on_turn_complete()
        self.assertTrue(gate.allow())
        gate.on_intent()
        self.assertFalse(gate.allow())
        gate.on_turn_complete()
        self.assertFalse(gate.allow())
        gate.on_submitted()
        self.assertTrue(gate.allow())
        gate.on_intent()
        gate.release()
        self.assertTrue(gate.allow())

    def test_the_camera_question_captures_when_the_preview_is_already_allowed(self):
        phrase = "Can you check my camera, I'm telling you what is that?"
        closed = VisionSession().interpret(phrase, new_utterance=True)
        self.assertEqual(closed["action"], "authorize")
        opened = VisionSession()
        opened.grant()
        first = opened.interpret(phrase, new_utterance=True)
        self.assertEqual(first["action"], "capture")
        info = opened.begin_capture()
        self.assertGreater(info["generation"], 0)
        again = opened.interpret(phrase, new_utterance=True)
        self.assertEqual(again["action"], "capture")
        self.assertTrue(same_look(info["generation"], again["action"]))
        self.assertEqual(opened.pending, info["generation"])
        self.assertLessEqual(VISION_TIMEOUT_SECONDS, 5)

    def test_the_camera_stays_closed_until_authorization(self):
        closed = VisionSession()
        decision = closed.interpret("what am I holding?")
        self.assertEqual(decision["action"], "authorize")
        self.assertFalse(closed.looking)
        info = closed.begin_capture()
        closed.grant()
        self.assertEqual(info["generation"], 0)
        self.assertFalse(closed.accept(info["generation"]))

    def test_stop_discards_a_late_frame_and_limits_the_rate(self):
        first = self.vision.begin_capture(now=10)
        self.assertTrue(self.vision.accept(first["generation"]))
        self.vision.mark_sent(now=10)
        second = self.vision.begin_capture(now=11)
        self.assertGreater(second["wait"], 0)
        self.vision.stop()
        self.assertFalse(self.vision.accept(second["generation"]))
        self.assertFalse(self.vision.frame_sent)

    def test_fragmented_speech_reaches_the_analyze_path(self):
        """The garbled physical question, delivered the way live transcripts arrive."""
        asked = "Can you see the can you see right now?"
        vision = VisionSession()
        vision.grant()
        vision.set_preview(True)
        question = ""
        calls = []
        fresh = True
        for piece in ("Can", "Can you", "Can you see", "Can you see the", asked):
            route = route_transcript(vision, question, piece, new_utterance=fresh)
            fresh = False
            question = route["question"]
            self.assertFalse(route["cancel"], piece)
            if route["call"] == "analyze":
                calls.append(route["question"])
                self.assertGreater(vision.begin_capture()["generation"], 0)
        self.assertTrue(calls)
        self.assertIn("see", calls[0])
        self.assertEqual(question, asked)
        # A turn boundary then a short correction must not drop the frame.
        trail = route_transcript(vision, question, "see right now", new_utterance=True)
        self.assertFalse(trail["cancel"])
        self.assertGreater(vision.pending, 0)
        # The whole sentence in one replacement transcript also analyzes.
        replaced = VisionSession()
        replaced.grant()
        replaced.set_preview(True)
        heard = ""
        heard = accumulate_user_transcript(heard, "Can you")
        heard = accumulate_user_transcript(heard, "see the can you see right now?")
        once = route_transcript(replaced, "", heard, new_utterance=True)
        self.assertEqual(once["call"], "analyze")
        self.assertIn("right now", once["question"])
        # A mishearing of the same request.
        misheard = route_transcript(
            VisionSession(),
            "",
            "Can you sea the can you sea right now?",
            new_utterance=True,
        )
        granted = VisionSession()
        granted.grant()
        misheard = route_transcript(granted, "", "Can you sea the can you sea right now?", new_utterance=True)
        self.assertEqual(misheard["call"], "analyze")
        # Unrelated speech does not analyze, and it cancels a look still waiting.
        for phrase in ("Hello, can you hear me?", "Are you here?", "what time is it?", "tell me about the weather"):
            closed = route_transcript(VisionSession(), "", phrase, new_utterance=True)
            self.assertIsNone(closed["call"], phrase)
            self.assertFalse(closed["cancel"], phrase)
        unrelated = route_transcript(vision, question, "what time is it?", new_utterance=True)
        self.assertIsNone(unrelated["call"])
        self.assertTrue(unrelated["cancel"])
        self.assertFalse(keeps_pending_look(asked, "what time is it?"))
        self.assertTrue(keeps_pending_look(asked, "see right now"))

    def test_the_camera_tool_waits_for_its_reply_before_the_frame_is_sent(self):
        self.assertEqual(CAMERA_TOOL["name"], "analyze_current_camera")
        self.assertIn("analyze_current_camera", SYSTEM_INSTRUCTION)
        self.assertIn("question", CAMERA_TOOL["parameters"]["properties"])
        self.assertFalse(camera_tool_allowed(False, False))
        self.assertTrue(camera_tool_allowed(True, False))
        self.assertTrue(camera_tool_allowed(False, True))
        delivery = CameraDelivery()
        self.assertFalse(delivery.on_reply_finished())
        delivery.arm()
        self.assertTrue(delivery.on_reply_finished())
        self.assertFalse(delivery.on_reply_finished())
        delivery.arm()
        delivery.stop()
        self.assertFalse(delivery.on_reply_finished())
        delivery.resume()
        delivery.arm()
        self.assertTrue(delivery.on_reply_finished())

    def test_ordinary_speech_is_ignored(self):
        self.assertEqual(self.vision.interpret("what time is it?")["action"], "ignore")
        self.assertEqual(self.vision.interpret("tell me about the weather")["action"], "ignore")

    def test_images_are_not_written_and_screen_capture_stays_off(self):
        with tempfile.TemporaryDirectory() as folder:
            before = list(Path(folder).iterdir())
            self.vision.interpret("look at this")
            self.vision.stop()
            self.assertEqual(before, list(Path(folder).iterdir()))
        self.assertFalse(CAMERA_CAPTURE_ENABLED)
        self.assertFalse(SCREEN_CAPTURE_ENABLED)


if __name__ == "__main__":
    unittest.main()
