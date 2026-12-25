import asyncio
import io
import time
import unittest
from types import SimpleNamespace

from PIL import Image

import ada
from ada import AudioLoop, tools
from input_control import UNVERIFIED_TARGET, VISUAL_PROMPT, InputSession, control_visible, plan_input, requested_label
from vision_session import CameraDelivery, OutputGate
from visual_target import map_target


def _jpeg():
    buffer = io.BytesIO()
    Image.new("RGB", (64, 40), "white").save(buffer, format="JPEG")
    return buffer.getvalue()


class _Session:
    def __init__(self):
        self.sent = []

    async def send_client_content(self, turns, turn_complete):
        self.sent.append((turns, turn_complete))


def _bind(loop):
    for name in (
        "_visual_log",
        "_fresh_owner_label",
        "_see_plan",
        "_remember_capture",
        "_aim_record",
        "_visual_response",
        "_perform_visual",
        "_deliver_visual_followup",
        "_cancel_visual_followup",
        "_fail_pointer_waiters",
        "_wake_pointer_grant",
        "_emit_pointer",
        "_vision_turn",
    ):
        setattr(loop, name, getattr(AudioLoop, name).__get__(loop))


class _Loop:
    def __init__(self):
        self.pointer = InputSession()
        self.pointer.grant()
        self.on_pointer = lambda payload: None
        self._pointer_waiters = {}
        self._pointer_pending = None
        self._pointer_grant_waiters = []
        self._output_gate = OutputGate()
        self._visual_capture = None
        self._visual_attempts = 0
        self._visual_followup = None
        self._visual_followup_task = None
        self._visual_delivery = CameraDelivery()
        self._owner_request = "click the youtube search bar"
        self._owner_request_at = time.monotonic()
        self._pointer_epoch = 1
        self.session = _Session()
        self.visual_calls = []
        self.pointer_calls = []
        self.jpeg = _jpeg()
        _bind(self)

    def clear_audio_queue(self):
        return None

    async def _request_pointer(self, plan):
        self.pointer_calls.append(plan)
        return {
            "code": "listed",
            "elements": [{"id": "0/1", "role": "AXTextField", "kind": "field", "title": "Address and search bar"}],
        }

    async def _request_visual(self, payload):
        self.visual_calls.append(dict(payload))
        if payload.get("kind") == "see":
            return {"code": "captured", "image": self.jpeg, "capture": "abc123def456abcd"}
        return {"code": "sent", "image": self.jpeg, "capture": ""}


class VisualWorkflowTests(unittest.TestCase):
    def test_tools_are_registered_for_the_live_session(self):
        names = {item.get("name") for item in tools[1]["function_declarations"] if isinstance(item, dict)}
        self.assertIn("aim_pointer", names)
        self.assertIn("report_target", names)
        self.assertIn("inspect_application", names)
        self.assertIn("write_python_file", names)
        self.assertIn("enter_text", names)

    def test_youtube_search_is_not_the_address_bar(self):
        elements = [{"title": "Address and search bar", "kind": "field"}]
        self.assertFalse(control_visible("youtube search bar", elements))
        self.assertEqual(requested_label("click the youtube search bar"), "youtube search bar")
        self.assertEqual(requested_label("write the program in thonny"), "editor")

    def test_missing_control_captures_and_delivers_a_screenshot(self):
        loop = _Loop()
        call = SimpleNamespace(id="inspect-1", name="inspect_application", args={"name": "Google Chrome"})
        response = asyncio.run(AudioLoop._answer_input_tool(loop, call))
        self.assertEqual(response.response["result"], VISUAL_PROMPT)
        self.assertFalse(getattr(response, "parts", None))
        self.assertNotIn(loop.jpeg, str(response.response).encode("utf-8", "ignore"))
        self.assertTrue(loop._output_gate.holding)
        note, image = loop._visual_followup[1], loop._visual_followup[0]
        self.assertEqual(image[:2], b"\xff\xd8")
        self.assertIn("abc123def456abcd", note)
        self.assertIn("report_target", note)
        loop._visual_delivery.arm()
        asyncio.run(AudioLoop._deliver_visual_followup(loop))
        turns, complete = loop.session.sent[0]
        self.assertTrue(complete)
        self.assertEqual(turns.parts[0].inline_data.data, loop.jpeg)
        self.assertIn("report_target", turns.parts[1].text)
        self.assertNotIn("Do not click", turns.parts[1].text)

    def test_rejected_click_uses_the_same_capture(self):
        loop = _Loop()

        async def rejected(self, plan):
            self.pointer_calls.append(plan)
            return {"code": "rejected", "elements": [{"id": "0/1", "title": "Address and search bar", "kind": "field"}]}

        loop._request_pointer = rejected.__get__(loop, _Loop)
        call = SimpleNamespace(
            id="click-1",
            name="click_element",
            args={"name": "Google Chrome", "element": "0/1", "label": "YouTube search bar"},
        )
        response = asyncio.run(AudioLoop._answer_input_tool(loop, call))
        self.assertEqual(response.response["result"], VISUAL_PROMPT)
        self.assertEqual(loop.visual_calls[0]["kind"], "see")
        self.assertEqual(loop.visual_calls[0]["label"], "YouTube search bar")

    def test_report_maps_the_box_and_keeps_the_typed_program(self):
        loop = _Loop()
        program = "print(1)\n"
        planned = plan_input("enter_text", {
            "name": "Thonny",
            "element": "",
            "text": program,
            "source": "generated",
        })
        self.assertEqual(planned["kind"], "see")
        self.assertEqual(planned["text"], program)
        call = SimpleNamespace(id="type-1", name="enter_text", args={
            "name": "Thonny", "text": program, "source": "generated",
        })
        asyncio.run(AudioLoop._answer_input_tool(loop, call))
        report = SimpleNamespace(id="box-1", name="report_target", args={
            "name": "Thonny",
            "capture": "abc123def456abcd",
            "region": "editor",
            "cues": "line_numbers",
            "x": 100,
            "y": 80,
            "w": 400,
            "h": 300,
        })
        asyncio.run(AudioLoop._answer_input_tool(loop, report))
        aim = loop.visual_calls[-1]
        self.assertEqual(aim["kind"], "aim")
        self.assertEqual((aim["x"], aim["y"], aim["w"], aim["h"]), (100, 80, 400, 300))
        self.assertEqual(aim["text"], program)
        point = map_target({"x": 100, "y": 80, "w": 400, "h": 300}, {"x": 0, "y": 0, "w": 1000, "h": 500})
        self.assertEqual(point, {"x": 300.0, "y": 115.0})

    def test_denied_upload_and_revocation_do_not_send_an_image(self):
        loop = _Loop()

        async def denied(self, payload):
            self.visual_calls.append(dict(payload))
            return {"code": "upload-denied", "image": b"", "capture": ""}

        loop._request_visual = denied.__get__(loop, _Loop)
        call = SimpleNamespace(
            id="aim-1",
            name="aim_pointer",
            args={"name": "Google Chrome", "label": "search bar", "action": "click"},
        )
        response = asyncio.run(AudioLoop._answer_input_tool(loop, call))
        self.assertIn("did not allow", response.response["result"])
        self.assertIsNone(loop._visual_followup)
        self.assertFalse(loop._output_gate.holding)

        loop._visual_followup = (loop.jpeg, "do not send")
        loop._visual_delivery.arm()
        asyncio.run(AudioLoop.revoke_pointer(loop, announce=False))
        self.assertIsNone(loop._visual_followup)
        self.assertFalse(loop.session.sent)

    def test_typing_fallback_keeps_the_approved_text_source(self):
        loop = _Loop()

        async def missing(self, plan):
            self.pointer_calls.append(plan)
            return {"code": "no-editor", "elements": []}

        loop._request_pointer = missing.__get__(loop, _Loop)
        call = SimpleNamespace(
            id="type-1",
            name="enter_text",
            args={"name": "Thonny", "element": "0/1", "text": "print(1)", "source": "generated"},
        )
        asyncio.run(AudioLoop._answer_input_tool(loop, call))
        self.assertEqual(loop.visual_calls[0]["kind"], "see")
        self.assertEqual(loop.visual_calls[0]["source"], "generated")
        self.assertEqual(loop.visual_calls[0]["text"], "print(1)")

    def test_visible_text_is_clicked_without_asking_for_a_box(self):
        loop = _Loop()
        original = ada.read_window
        ada.read_window = lambda image: [{"text": "Shorts", "x": 40, "y": 220, "w": 70, "h": 24}]
        try:
            call = SimpleNamespace(
                id="click-shorts",
                name="click_element",
                args={"name": "Google Chrome", "element": "", "label": "YouTube Shorts"},
            )
            response = asyncio.run(AudioLoop._answer_input_tool(loop, call))
        finally:
            ada.read_window = original
        self.assertNotEqual(response.response["result"], VISUAL_PROMPT)
        self.assertNotIn("coordinates", response.response["result"])
        self.assertEqual([item["kind"] for item in loop.visual_calls], ["see", "aim"])
        self.assertEqual((loop.visual_calls[1]["x"], loop.visual_calls[1]["y"]), (40, 220))
        self.assertIn("Do not call report_target", loop._visual_followup[1])

    def test_a_bad_box_retries_instead_of_asking_for_coordinates(self):
        loop = _Loop()
        call = SimpleNamespace(id="see-1", name="aim_pointer", args={
            "name": "Google Chrome", "label": "Your channel", "action": "click",
        })
        asyncio.run(AudioLoop._answer_input_tool(loop, call))
        bad = SimpleNamespace(id="box-bad", name="report_target", args={
            "name": "Google Chrome", "capture": "abc123def456abcd", "region": "control", "cues": "document",
        })
        response = asyncio.run(AudioLoop._answer_input_tool(loop, bad))
        self.assertEqual(response.response["result"], VISUAL_PROMPT)
        self.assertNotIn("not usable", response.response["result"])
        self.assertGreaterEqual(len(loop.visual_calls), 2)
        self.assertEqual(loop.visual_calls[-1]["kind"], "see")
        loop._visual_attempts = 3
        loop._visual_capture = {
            "id": "abc123def456abcd",
            "name": "Google Chrome",
            "action": "click",
            "text": "",
            "label": "Your channel",
            "preview": False,
            "image_w": 64,
            "image_h": 40,
            "at": time.monotonic(),
        }
        exhausted = asyncio.run(AudioLoop._answer_input_tool(loop, bad))
        self.assertEqual(exhausted.response["result"], UNVERIFIED_TARGET)
        self.assertIn("Do not ask for coordinates", exhausted.response["result"])


if __name__ == "__main__":
    unittest.main()
