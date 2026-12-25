import asyncio
import unittest

from kasa_agent import KASA_AVAILABLE, KasaAgent


class OptionalKasaTests(unittest.TestCase):
    def test_agent_imports_without_requiring_live_devices(self):
        agent = KasaAgent()
        self.assertEqual(agent.devices, {})
        self.assertEqual(agent.name_to_hsv("blue")[0], 240)

    def test_missing_library_degrades_without_startup_failure(self):
        if KASA_AVAILABLE:
            self.skipTest("python-kasa is installed in this development environment.")
        agent = KasaAgent(known_devices=[{"ip": "192.0.2.10", "alias": "Lamp"}])
        asyncio.run(agent.initialize())
        self.assertEqual(asyncio.run(agent.discover_devices()), [])
        self.assertFalse(asyncio.run(agent.turn_on("192.0.2.10")))
        self.assertFalse(asyncio.run(agent.turn_off("192.0.2.10")))
        self.assertFalse(asyncio.run(agent.set_brightness("192.0.2.10", 40)))
        self.assertFalse(asyncio.run(agent.set_color("192.0.2.10", "blue")))


if __name__ == "__main__":
    unittest.main()
