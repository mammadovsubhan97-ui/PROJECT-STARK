import asyncio
import unittest
from types import SimpleNamespace

from ada import AudioLoop
from input_control import InputSession, input_result


class _Gate:
    def __init__(self):
        self.holding = False

    def on_intent(self):
        self.holding = True

    def release(self):
        self.holding = False


class _Pointer:
    def __init__(self, authorized=False):
        self.pointer = InputSession()
        self.pointer.authorized = authorized
        self.on_pointer = object()
        self._pointer_pending = None
        self._output_gate = _Gate()
        self.performed = None
        self.waited = False
        self.opened = False
        self._visual_followup = None
        self._visual_log = lambda *args, **kwargs: None

    def clear_audio_queue(self):
        return None

    def _schedule_pointer_timeout(self, generation):
        self.scheduled = generation

    def _emit_pointer(self, **extra):
        self.opened = extra.get("command") == "open"

    async def _wait_for_pointer_grant(self):
        self.waited = True
        return False

    async def _request_pointer(self, plan):
        self.performed = plan
        return {"code": "clicked", "elements": []}

    async def _perform_pointer(self, plan):
        self.performed = plan
        return "The control in search was left-clicked. Say only that."


def _click(name="Google Chrome"):
    return SimpleNamespace(
        id="click-1",
        name="click_element",
        args={"name": name, "element": "0/1", "label": "YouTube search bar"},
    )


class PointerGrantTests(unittest.TestCase):
    def test_authorized_click_does_not_crash(self):
        stub = _Pointer(authorized=True)

        response = asyncio.run(AudioLoop._answer_input_tool(stub, _click()))

        self.assertFalse(stub.waited)
        self.assertEqual(stub.performed["name"], "Google Chrome")
        self.assertIn("left-clicked", response.response["result"])
        self.assertFalse(stub._output_gate.holding)

    def test_denied_timeout_and_failed_permission_return_tool_results(self):
        denied = _Pointer(authorized=False)
        response = asyncio.run(AudioLoop._answer_input_tool(denied, _click()))
        self.assertTrue(denied.waited)
        self.assertEqual(response.response["result"], input_result("denied"))

        failed = _Pointer(authorized=False)

        async def explode(self):
            raise RuntimeError("prompt failed")

        failed._wait_for_pointer_grant = explode.__get__(failed, _Pointer)
        response = asyncio.run(AudioLoop._answer_input_tool(failed, _click()))
        self.assertEqual(response.response["result"], input_result("denied"))
        self.assertIsNone(failed._pointer_pending)

        approved = _Pointer(authorized=False)

        async def allow(self):
            self.pointer.authorized = True
            return True

        approved._wait_for_pointer_grant = allow.__get__(approved, _Pointer)
        response = asyncio.run(AudioLoop._answer_input_tool(approved, _click()))
        self.assertIn("left-clicked", response.response["result"])

    def test_missing_permission_channel_does_not_crash(self):
        stub = _Pointer(authorized=False)
        stub.on_pointer = None
        response = asyncio.run(AudioLoop._answer_input_tool(stub, _click()))
        self.assertIn("Allow dialog", response.response["result"])
        self.assertFalse(stub._output_gate.holding)


if __name__ == "__main__":
    unittest.main()
