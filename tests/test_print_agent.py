import json
import tempfile
import unittest
from pathlib import Path

from bambu_studio import flatten_profile, resolve_bed_type, studio_status, write_flat_profiles
from print_agent import (
    PHYSICAL_PRINT_START,
    PHYSICAL_PRINTER_COMMANDS,
    PrintAgent,
    is_print_stop,
    spoken_connect_handoff,
    spoken_slice_result,
)


class PrintAgentTests(unittest.TestCase):
    def test_physical_commands_stay_disabled(self):
        self.assertTrue(PHYSICAL_PRINTER_COMMANDS)
        self.assertTrue(PHYSICAL_PRINT_START)
        agent = PrintAgent(project_root=tempfile.mkdtemp(), open_connect=False)
        self.assertIsNone(agent.start_print())
        self.assertIn("PRINT", agent.last_error)
        agent.grant()
        self.assertIsNone(agent.start_print())
        self.assertIn("not connected", agent.last_error.lower())
        self.assertIsNone(agent.pause_print())
        stopped = agent.cancel_print()
        self.assertEqual(stopped["kind"], "open")
        self.assertEqual(stopped["command"], "stop")

    def test_print_grant_starts_off_and_stop_phrase_is_recognised(self):
        agent = PrintAgent(project_root=tempfile.mkdtemp())
        self.assertFalse(agent.enabled)
        agent.grant()
        self.assertTrue(agent.enabled)
        agent.revoke()
        self.assertFalse(agent.enabled)
        self.assertTrue(is_print_stop("Jarvis, stop using the printer"))
        self.assertFalse(is_print_stop("slice StarkCube"))

    def test_stl_import_stays_inside_approved_export_folders(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            blender = root / "projects" / "blender" / "exports"
            blender.mkdir(parents=True)
            (blender / "StarkCube.stl").write_bytes(b"solid")
            outsider = root / "secret.stl"
            outsider.write_bytes(b"no")
            agent = PrintAgent(project_root=root, home=root / "home")
            imported = agent.import_stl("StarkCube.stl")
            self.assertTrue(imported.is_file())
            self.assertEqual(imported.read_bytes(), b"solid")
            with self.assertRaises(Exception):
                agent.resolve_stl("../secret.stl")
            with self.assertRaises(Exception):
                agent.resolve_stl("missing.stl")

    def test_dashboard_reports_offline_printer_and_empty_ams(self):
        agent = PrintAgent(project_root=tempfile.mkdtemp())
        dash = agent.dashboard()
        self.assertFalse(dash["printer_connected"])
        self.assertTrue(dash["physical_commands"])
        self.assertFalse(dash["print_start_held"])
        self.assertEqual(dash["ams_slots"], [])
        self.assertIsNone(dash["temperatures"])
        self.assertIn("approval", dash["note"].lower())

    @unittest.skipUnless(studio_status()["installed"], "Bambu Studio is not installed")
    def test_flattened_pla_profile_has_density(self):
        filament = flatten_profile("filament", "Bambu PLA Basic @BBL P2S")
        density = filament.get("filament_density")
        if isinstance(density, list):
            density = density[0]
        self.assertEqual(str(density), "1.26")

    @unittest.skipUnless(
        studio_status()["installed"]
        and Path("projects/blender/exports/StarkCube.stl").is_file(),
        "Bambu Studio or StarkCube.stl is missing",
    )
    def test_offline_slice_of_starkcube_reports_time_and_filament(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = Path("projects/blender/exports/StarkCube.stl")
            exports = root / "projects" / "blender" / "exports"
            exports.mkdir(parents=True)
            (exports / "StarkCube.stl").write_bytes(source.read_bytes())
            agent = PrintAgent(project_root=root, home=root / "home")
            denied = agent.slice_model("StarkCube.stl")
            self.assertIsNone(denied)
            self.assertIn("PRINT", agent.last_error)
            agent.grant()
            result = agent.slice_model("StarkCube.stl")
            self.assertIsNotNone(result, agent.last_error)
            self.assertGreater(result["time_seconds"], 60)
            self.assertGreater(result["filament_g"], 1)
            self.assertFalse(result["physical_print"])
            self.assertEqual(result["machine"], "Bambu Lab P2S 0.4 nozzle")
            self.assertEqual(result["process"], "0.20mm Standard @BBL P2S")
            self.assertEqual(result["filament_profile"], "Bambu PLA Basic @BBL P2S")
            self.assertEqual(result["bed_type"], "Textured PEI Plate")
            spoken = spoken_slice_result(result)
            self.assertIn("no print was started", spoken)
            self.assertIn("grams", spoken)
            self.assertIn("P2S", spoken)
            summary_path = root / "projects" / "print" / "jobs" / result["job"] / "summary.json"
            saved = json.loads(summary_path.read_text(encoding="utf-8"))
            saved.pop("bed_type", None)
            saved.pop("filament_colour", None)
            summary_path.write_text(json.dumps(saved), encoding="utf-8")
            restored = PrintAgent(project_root=root, home=root / "home")
            dash = restored.dashboard()
            self.assertEqual(dash["slice"]["bed_type"], "Textured PEI Plate")
            self.assertTrue(dash["slice"].get("filament_colour"))

    @unittest.skipUnless(studio_status()["installed"], "Bambu Studio is not installed")
    def test_p2s_slice_profiles_use_textured_pei_and_requested_colour(self):
        self.assertEqual(resolve_bed_type(), "Textured PEI Plate")
        with self.assertRaises(Exception):
            resolve_bed_type("Cool Plate")
        with tempfile.TemporaryDirectory() as tmp:
            profiles = write_flat_profiles(Path(tmp), "0.4", "PLA", colour="#C12E1F")
            self.assertEqual(profiles["bed_type"], "Textured PEI Plate")
            self.assertEqual(profiles["filament_colour"], "#C12E1F")
            machine = json.loads(Path(profiles["paths"]["machine"]).read_text(encoding="utf-8"))
            process = json.loads(Path(profiles["paths"]["process"]).read_text(encoding="utf-8"))
            filament = json.loads(Path(profiles["paths"]["filament"]).read_text(encoding="utf-8"))
            self.assertEqual(machine["curr_bed_type"], "Textured PEI Plate")
            self.assertEqual(process["curr_bed_type"], "Textured PEI Plate")
            self.assertEqual(filament["filament_colour"], ["#C12E1F"])
            self.assertIn("Cool Plate", machine.get("not_support_bed_type") or "")

    def test_connect_handoff_does_not_claim_the_printer_changed_state(self):
        snapshot = {"state": "RUNNING", "progress_percent": 12, "time_remaining": 8, "layer_num": 4, "total_layer_num": 100}
        started = spoken_connect_handoff({"kind": "import"}, snapshot=snapshot)
        self.assertIn("does not start the print", started)
        self.assertIn("Progress is 12 percent", started)
        paused = spoken_connect_handoff({"kind": "open", "command": "pause"}, snapshot=snapshot)
        self.assertIn("did not pause the printer", paused)
        self.assertNotIn("The print was paused", paused)
        resumed = spoken_connect_handoff({"kind": "open", "command": "resume"}, snapshot=snapshot)
        self.assertIn("did not resume the printer", resumed)
        stopped = spoken_connect_handoff({"kind": "open", "command": "stop"}, snapshot=snapshot)
        self.assertIn("did not stop the printer", stopped)
        self.assertIn("RUNNING", stopped)
        self.assertNotIn("The print was stopped", stopped)
        self.assertNotIn("emergency stop", stopped.lower())

    def test_dashboard_and_window_do_not_claim_connect_stopped_the_printer(self):
        agent = PrintAgent(project_root=tempfile.mkdtemp())
        note = agent.dashboard()["note"]
        self.assertIn("open Bambu Connect", note)
        self.assertIn("do not pause, resume, or stop the printer", note)
        window = Path(__file__).resolve().parents[1] / "src" / "components" / "PrinterWindow.jsx"
        source = window.read_text(encoding="utf-8")
        self.assertIn("OPEN CONNECT TO PAUSE", source)
        self.assertIn("OPEN CONNECT TO RESUME", source)
        self.assertIn("OPEN CONNECT TO STOP", source)
        self.assertNotIn("EMERGENCY STOP", source)
        self.assertNotIn(">PAUSE<", source)
        self.assertNotIn(">RESUME<", source)

    def test_cancelled_dashboard_hides_raw_print_error_and_keeps_genuine_failure(self):
        agent = PrintAgent(project_root=tempfile.mkdtemp(), open_connect=False)
        agent.grant()
        agent.transport = type("T", (), {})()
        cancelled = {
            "connected": True,
            "state": "FAILED",
            "print_error": 50348044,
            "fail_reason": 117473283,
            "progress_percent": 0,
            "hms": ["83952640:196610"],
            "ams_slots": [],
        }
        agent.transport.snapshot = lambda: dict(cancelled)
        dash = agent.dashboard()
        self.assertEqual(dash["state"], "cancelled")
        self.assertEqual(dash["job_outcome"], "cancelled")
        self.assertIsNone(dash["print_error"])
        genuine = dict(cancelled, print_error=117473283, fail_reason=117473283)
        agent.transport.snapshot = lambda: dict(genuine)
        failed = agent.dashboard()
        self.assertEqual(failed["state"], "FAILED")
        self.assertEqual(failed["job_outcome"], "failed")
        self.assertEqual(failed["print_error"], 117473283)
        self.assertIn("failed job", failed["note"])


if __name__ == "__main__":
    unittest.main()
