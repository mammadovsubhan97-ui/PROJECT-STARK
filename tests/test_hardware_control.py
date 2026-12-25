import unittest

from hardware_control import (
    SimulatedHardwareControl,
    hardware_control_event,
    hardware_may_activate,
    normalize_hardware_mode,
)


class HardwareControlTests(unittest.TestCase):
    def test_hardware_mode_defaults_off(self):
        self.assertEqual(normalize_hardware_mode(None), "off")
        self.assertEqual(normalize_hardware_mode("usb"), "off")
        self.assertEqual(normalize_hardware_mode("simulated"), "simulated")

    def test_safe_lab_actions_are_allowed(self):
        self.assertTrue(hardware_may_activate("rotate_left"))
        self.assertTrue(hardware_may_activate("zoom_in"))
        self.assertTrue(hardware_may_activate("inspect"))
        self.assertTrue(hardware_control_event("presentation_on")["ok"])

    def test_sensitive_approvals_stay_blocked(self):
        for action in ("approve", "start_print", "login_done", "grant_print", "print_start"):
            self.assertFalse(hardware_may_activate(action))
            self.assertFalse(hardware_control_event(action, "usb")["ok"])

    def test_simulated_station_queues_only_safe_actions(self):
        station = SimulatedHardwareControl()
        self.assertTrue(station.press("rotate_right")["ok"])
        self.assertFalse(station.press("start_print")["ok"])
        events = station.read_events()
        self.assertEqual([event["action"] for event in events], ["rotate_right"])
        self.assertEqual(station.list_devices(), [])


if __name__ == "__main__":
    unittest.main()
