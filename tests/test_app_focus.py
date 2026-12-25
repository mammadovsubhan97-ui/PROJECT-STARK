import unittest

from launch import result_message
from input_control import input_result
from personality import SYSTEM_INSTRUCTION
from calculator_input import expected_result


class AppFocusTests(unittest.TestCase):
    def test_already_open_continues_the_requested_action(self):
        message = result_message("already-open", "Calculator")
        self.assertIn("already open", message)
        self.assertIn("in front", message)
        self.assertIn("continue", message.lower())
        self.assertNotIn("Say that in one short sentence.", message)
        self.assertIn("could not be verified", result_message("unverified"))

    def test_unconfirmed_focus_does_not_act(self):
        message = input_result("not-front", "Calculator")
        self.assertIn("not the front window", message)
        self.assertIn("Do not act", message)
        self.assertIn("could not be confirmed", message)

    def test_follow_up_calculations_keep_the_current_application(self):
        self.assertIn("already open", SYSTEM_INSTRUCTION)
        self.assertIn("in front", SYSTEM_INSTRUCTION)
        self.assertIn("continue", SYSTEM_INSTRUCTION.lower())
        self.assertIn("follow-up", SYSTEM_INSTRUCTION.lower())
        self.assertEqual(expected_result("Now calculate 247 multiplied by 36"), 8892)
        self.assertEqual(expected_result("Calculate 144 divided by 12"), 12)
        self.assertEqual(expected_result("125 multiplied by 48"), 6000)


if __name__ == "__main__":
    unittest.main()
