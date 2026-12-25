import unittest

from calculator_input import (
    calculator_display,
    calculator_keys,
    calculator_result,
    display_matches,
    expected_result,
    pointer_result,
)


class CalculatorInputTests(unittest.TestCase):
    def test_requested_product_is_6000_and_a_dropped_digit_is_not(self):
        self.assertEqual(expected_result("What is 125 multiplied by 48?"), 6000)
        self.assertEqual(expected_result("Now calculate 247 multiplied by 36"), 8892)
        self.assertEqual(expected_result("Calculate 144 divided by 12"), 12)
        self.assertEqual(expected_result("125*48="), 6000)
        self.assertEqual(calculator_keys("125*48="), ["1", "2", "5", "Multiply", "4", "8", "Equals"])
        self.assertTrue(display_matches("6000", 6000))
        self.assertFalse(display_matches("1200", 6000))
        failed = calculator_result("1200", "125 multiplied by 48")
        self.assertIn("1200", failed)
        self.assertIn("6000", failed)
        self.assertIn("Do not claim", failed)
        passed = calculator_result("6000", "125 multiplied by 48")
        self.assertIn("matches the requested result 6000", passed)

    def test_display_uses_the_current_value_not_the_expression(self):
        observations = [
            {"text": "25x48", "y": 40},
            {"text": "1200", "y": 90},
        ]
        self.assertEqual(calculator_display(observations), "1200")
        self.assertEqual(calculator_keys("12a"), [])
        chrome = pointer_result(
            {"name": "Google Chrome", "subject": "Google Chrome"},
            {"code": "clicked"},
        )
        self.assertIn("left-clicked", chrome)
        mismatch = pointer_result(
            {"name": "Calculator", "subject": "Calculator", "text": "125*48="},
            {"code": "entered", "detail": "1200"},
            "125 multiplied by 48",
        )
        self.assertIn("Do not claim", mismatch)


if __name__ == "__main__":
    unittest.main()
