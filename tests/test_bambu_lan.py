import json
import os
import tempfile
import unittest
from pathlib import Path

from bambu_lan import (
    READ_ONLY_REQUESTS,
    apply_report,
    merge_report,
    mqtt_connect_packet,
    mqtt_publish_packet,
    mqtt_subscribe_packet,
    parse_firmware,
    parse_printer_report,
    spoken_printer_status,
)
from bambu_studio import filament_profile_name, machine_profile_name, process_profile_name
from print_agent import PHYSICAL_PRINT_START, PHYSICAL_PRINTER_COMMANDS, PrintAgent
from printer_credentials import CredentialError, load_credentials, public_credentials, save_credentials


SAMPLE_REPORT = {
    "print": {
        "gcode_state": "IDLE",
        "mc_percent": 0,
        "mc_remaining_time": 0,
        "nozzle_temper": 24.5,
        "nozzle_target_temper": 0,
        "bed_temper": 23.0,
        "bed_target_temper": 0,
        "nozzle_diameter": "0.4",
        "ams": {
            "ams": [
                {
                    "id": "0",
                    "humidity": "2",
                    "tray": [
                        {"id": "0", "tray_type": "PLA", "tray_color": "FF0000FF", "remain": 76},
                        {"id": "1", "tray_type": "PETG", "tray_color": "00FF00FF", "remain": 41},
                        {"id": "2"},
                        {"id": "3", "tray_type": "PLA", "tray_color": "FFFFFFFF", "remain": 12},
                    ],
                }
            ]
        },
    }
}


class BambuLanTests(unittest.TestCase):
    def test_report_parser_reads_status_temperatures_nozzle_and_ams(self):
        parsed = parse_printer_report(SAMPLE_REPORT)
        self.assertEqual(parsed["state"], "IDLE")
        self.assertEqual(parsed["progress_percent"], 0)
        failed = parse_printer_report({"print": {"gcode_state": "FAILED", "mc_percent": 0, "layer_num": 0, "total_layer_num": 100, "print_error": 0, "fail_reason": 117473283}})
        self.assertEqual(failed["state"], "FAILED")
        self.assertEqual(failed["progress_percent"], 0)
        self.assertEqual(failed["fail_reason"], 117473283)
        running = parse_printer_report({"print": {"gcode_state": "RUNNING", "mc_percent": 12, "mc_remaining_time": 8, "layer_num": 4, "total_layer_num": 100}})
        self.assertEqual(running["state"], "RUNNING")
        self.assertEqual(running["progress_percent"], 12)
        self.assertEqual(running["layer_num"], 4)
        self.assertEqual(parsed["temperatures"]["nozzle"], 24.5)
        self.assertEqual(parsed["temperatures"]["bed"], 23.0)
        self.assertEqual(parsed["nozzle_mm"], "0.4")
        self.assertEqual(len(parsed["ams_slots"]), 4)
        self.assertEqual(parsed["ams_slots"][0]["material"], "PLA")
        self.assertEqual(parsed["ams_slots"][0]["label"], "A1")
        self.assertEqual(parsed["ams_slots"][0]["color"], "#FF0000")
        self.assertEqual(parsed["ams_slots"][0]["remain_percent"], 76)
        self.assertTrue(parsed["ams_slots"][2]["empty"])
        self.assertIsNone(parsed["sdcard"])

    def test_mqtt_packets_are_status_only(self):
        connect = mqtt_connect_packet("jarvis-test", "bblp", "12345678")
        subscribe = mqtt_subscribe_packet("device/01S00A000000000/report")
        self.assertEqual(connect[0], 0x10)
        self.assertEqual(subscribe[0], 0x82)
        self.assertNotIn(b"print", connect)
        self.assertNotIn(b"gcode_file", subscribe)
        for payload in READ_ONLY_REQUESTS:
            packet = mqtt_publish_packet("device/01S00A000000000/request", payload)
            self.assertEqual(packet[0], 0x30)
            self.assertNotIn(b"project_file", packet)
            self.assertNotIn(b"gcode_line", packet)
            self.assertNotIn(b"pause", packet)
            self.assertTrue(b"pushall" in packet or b"get_version" in packet)

    def test_p2s_profiles_and_delta_merge(self):
        self.assertEqual(machine_profile_name("0.4"), "Bambu Lab P2S 0.4 nozzle")
        self.assertEqual(process_profile_name("0.4"), "0.20mm Standard @BBL P2S")
        self.assertEqual(filament_profile_name("PLA", "0.4"), "Bambu PLA Basic @BBL P2S")
        merged = merge_report(
            {"print": {"gcode_state": "IDLE", "nozzle_temper": 24.0, "ams": {"ams": [{"id": "0"}]}}},
            {"print": {"nozzle_temper": 25.5}},
        )
        self.assertEqual(merged["print"]["gcode_state"], "IDLE")
        self.assertEqual(merged["print"]["nozzle_temper"], 25.5)
        firmware = parse_firmware({"info": {"module": [{"name": "ota", "sw_ver": "01.01.02.03"}]}})
        self.assertEqual(firmware, "01.01.02.03")

    def test_status_snapshot_replaces_stale_running_progress(self):
        stale = {
            "print": {
                "gcode_state": "RUNNING",
                "mc_percent": 12,
                "print_error": 0,
                "nozzle_temper": 210,
                "ams": {"ams": [{"id": "0"}]},
            }
        }
        delta = {"print": {"nozzle_temper": 208}}
        merged = apply_report(stale, delta)
        self.assertEqual(merged["print"]["gcode_state"], "RUNNING")
        self.assertEqual(merged["print"]["mc_percent"], 12)
        snapshot = apply_report(stale, {
            "print": {
                "gcode_state": "FAILED",
                "mc_percent": 0,
                "print_error": 0,
                "fail_reason": 117473283,
                "nozzle_temper": 32,
            }
        })
        self.assertEqual(snapshot["print"]["gcode_state"], "FAILED")
        self.assertEqual(snapshot["print"]["mc_percent"], 0)
        self.assertEqual(snapshot["print"]["print_error"], 0)
        self.assertEqual(snapshot["print"]["ams"], {"ams": [{"id": "0"}]})
        parsed = parse_printer_report(snapshot)
        self.assertEqual(parsed["state"], "FAILED")
        self.assertEqual(parsed["progress_percent"], 0)

    def test_credentials_stay_local_and_are_not_echoed(self):
        with tempfile.TemporaryDirectory() as tmp:
            saved = save_credentials("192.168.1.50", "01S00A123456789", "87654321", tmp)
            self.assertEqual(saved, {"saved": True, "host": "192.168.1.50", "serial": "01S00A123456789"})
            self.assertNotIn("access_code", saved)
            loaded = load_credentials(tmp)
            self.assertEqual(loaded["access_code"], "87654321")
            path = Path(tmp) / "printer_credentials.json"
            self.assertEqual(oct(path.stat().st_mode & 0o777), "0o600")
            self.assertEqual(public_credentials(loaded)["saved"], True)
            with self.assertRaises(CredentialError):
                save_credentials("8.8.8.8", "01S00A123456789", "87654321", tmp)
            agent = PrintAgent(project_root=tmp)
            agent.backend_dir = Path(tmp)
            agent.grant()
            reused = agent.save_printer_credentials("192.168.1.50", "01S00A123456789", "")
            self.assertEqual(reused["saved"], True)
            self.assertEqual(load_credentials(tmp)["access_code"], "87654321")
            empty = Path(tmp) / "empty"
            empty.mkdir()
            missing = PrintAgent(project_root=tmp)
            missing.backend_dir = empty
            missing.grant()
            with self.assertRaises(CredentialError):
                missing.save_printer_credentials("192.168.1.51", "01S00A123456789", "")

    def test_connect_stays_off_until_print_and_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            agent = PrintAgent(project_root=tmp)
            agent.backend_dir = Path(tmp)
            self.assertTrue(PHYSICAL_PRINTER_COMMANDS)
            self.assertTrue(PHYSICAL_PRINT_START)
            self.assertFalse(agent.connect_printer())
            self.assertIn("PRINT", agent.last_error)
            agent.grant()
            self.assertFalse(agent.connect_printer())
            self.assertIn("approval", agent.last_error)
            agent.approve_connect()
            self.assertFalse(agent.connect_printer())
            self.assertIn("Save the printer", agent.last_error)
            self.assertIsNone(agent.start_print())
            spoken = agent.spoken_status()
            self.assertIn("not saved", spoken)
            self.assertIn("LAN access code", spoken)
            agent.revoke()
            self.assertFalse(agent.connect_approved)

    def test_spoken_status_does_not_include_an_access_code(self):
        text = spoken_printer_status({
            "credentials_saved": True,
            "connect_approved": True,
            "printer_connected": True,
            "state": "IDLE",
            "temperatures": {"nozzle": 25, "bed": 24},
            "progress_percent": 0,
            "time_remaining_min": 0,
            "nozzle_mm": "0.4",
            "ams_slots": [{"slot": "0", "label": "A1", "material": "PLA", "color": "#FF0000", "remain_percent": 76}],
            "layer_num": 12,
            "total_layer_num": 200,
        })
        self.assertIn("Nozzle temperature", text)
        self.assertIn("AMS 2 Pro", text)
        self.assertIn("A1", text)
        self.assertIn("Layer 12 of 200", text)
        self.assertIn("P2S", text)
        self.assertNotIn("access code", text.lower())
        self.assertNotIn("P1S", text)


if __name__ == "__main__":
    unittest.main()
