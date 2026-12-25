import unittest

from input_control import (
    acceptable_source,
    blocked_application,
    input_payload,
    input_result,
    is_input_cancel,
    is_input_stop,
    needs_preview,
    plan_input,
    sensitive_label,
    sign_input,
)


class InputPolicyTests(unittest.TestCase):
    def test_terminals_passwords_and_untrusted_sources_are_refused(self):
        self.assertTrue(blocked_application("Terminal"))
        self.assertIn("Google Chrome", plan_input("inspect_application", {"name": "Safari"})["message"])
        self.assertIn("Google Chrome", input_result("use-chrome"))
        self.assertTrue(sensitive_label("Run"))
        self.assertNotIn("kind", plan_input("enter_text", {
            "name": "Thonny",
            "element": "0",
            "text": "print(1)",
            "source": "screenshot",
        }))
        self.assertIn("not approved", plan_input("press_shortcut", {"name": "Thonny", "shortcut": "f5"})["message"])
        self.assertIn("not approved", plan_input("press_shortcut", {"name": "Thonny", "shortcut": "cmd+v"})["message"])

    def test_generated_code_is_previewed_and_a_short_dictation_is_not(self):
        code = "def add(a, b):\n    return a + b\n"
        planned = plan_input("enter_text", {
            "name": "Thonny",
            "element": "0/1",
            "text": code,
            "source": "generated",
        })
        self.assertEqual(planned["kind"], "type")
        self.assertTrue(planned["preview"])
        self.assertEqual(planned["source"], "generated")
        self.assertFalse(needs_preview("Set the title to Notes.", "dictated"))
        self.assertFalse(needs_preview("one\ntwo", "dictated"))
        self.assertNotIn("kind", plan_input("enter_text", {
            "name": "Thonny",
            "element": "0/1",
            "text": "print(\"hello\")\n",
            "source": "dictated",
        }))
        self.assertTrue(acceptable_source("dictated", "jarvis"))
        self.assertTrue(plan_input("click_element", {"name": "Thonny", "element": "1", "label": "Run"})["confirm"])

    def test_stop_and_cancel_phrases(self):
        self.assertTrue(is_input_stop("Jarvis, emergency stop"))
        self.assertTrue(is_input_cancel("cancel that"))
        self.assertFalse(is_input_stop("stop controlling my computer"))

    def test_failures_name_the_cause(self):
        self.assertIn("enable JARVIS Beta Input", input_result("accessibility"))
        self.assertIn("not the front window", input_result("not-front", "Google Chrome"))
        self.assertIn("id=1", input_result("rejected", "Google Chrome", [{"id": "1", "role": "AXTextField", "kind": "search", "title": "Search"}]))
        self.assertNotIn("unavailable", input_result("waiting").lower())
        self.assertNotIn("unavailable", input_result("accessibility").lower())
        self.assertIn("unexpected dialog", input_result("dialog").lower())
        self.assertIn("Nothing was clicked", input_result("dialog"))
        self.assertIn("file-opening panel", input_result("open-panel").lower())
        self.assertIn("Nothing was typed", input_result("open-panel"))
        self.assertIn("Do not claim", input_result("calculator-mismatch", detail="1200"))
        self.assertIn("More than one application", input_result("ambiguous", "Calculator"))
        self.assertIn("editor could not be distinguished", input_result("ambiguous", "Thonny", detail="target"))
        self.assertIn("window-not-listed", input_result("failed", "Calculator", detail="window-not-listed"))

    def test_signature_matches_the_electron_payload(self):
        payload = input_payload("type", "Thonny", 4, 1, element="0/1", text="print(1)\n", preview=True, source="generated")
        signature = sign_input(payload, "ab" * 32)
        self.assertEqual(signature, "af150158089c3e54e3a6f9a9767790b2451b314e6c4f651d86678025ae92380a")
        self.assertEqual(len(signature), 64)
        self.assertEqual(payload["preview"], "true")
        self.assertNotIn("print(1)", signature)


if __name__ == "__main__":
    unittest.main()
