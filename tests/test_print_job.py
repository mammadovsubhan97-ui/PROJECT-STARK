import json
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree

from bambu_print import (
    PrintJobError,
    ams_mapping_for,
    cancelled_job_ready,
    describe_hms,
    job_outcome,
    describe_print_error,
    describe_upload_error,
    hms_ecode,
    project_file_command,
    read_slice_job,
    select_ams_slot,
    slot_label,
    validate_prepared_job,
)
from print_agent import PHYSICAL_PRINT_START, PrintAgent

SLOTS = [
    {"slot": "0", "label": "A1", "material": "PLA", "color": "#C4A484", "remain_percent": 30, "empty": False},
    {"slot": "1", "label": "A2", "material": "PLA", "color": "#FF69B4", "remain_percent": 80, "empty": False},
    {"slot": "2", "label": "A3", "material": "PLA", "color": "#C12E1F", "remain_percent": 50, "empty": False},
    {"slot": "3", "label": "A4", "material": None, "color": None, "remain_percent": None, "empty": True},
]


class FakeTransport:
    def __init__(self, snapshot, reject_unsigned=False):
        self._snapshot = snapshot
        self.uploads = []
        self.commands = []
        self.reject_unsigned = reject_unsigned

    def snapshot(self):
        return dict(self._snapshot)

    def upload(self, path, name):
        self.uploads.append(name)

    def publish(self, payload):
        self.commands.append(payload)
        command = ((payload or {}).get("print") or {}).get("command")
        if command == "project_file":
            if self.reject_unsigned:
                self._snapshot["hms"] = ["83887360:65543"]
                self._snapshot["state"] = "IDLE"
            else:
                self._snapshot["state"] = "RUNNING"


class PrintJobTests(unittest.TestCase):
    def test_ams_slots_use_a1_to_a4_labels(self):
        self.assertEqual(slot_label("0"), "A1")
        self.assertEqual(slot_label("1"), "A2")
        self.assertEqual(slot_label("2"), "A3")
        self.assertEqual(slot_label("3"), "A4")

    def test_selects_matching_material_and_colour(self):
        chosen = select_ams_slot(SLOTS, "PLA", "red")
        self.assertEqual(chosen["label"], "A3")
        pla = select_ams_slot(SLOTS, "PLA")
        self.assertEqual(pla["label"], "A2")
        with self.assertRaises(PrintJobError):
            select_ams_slot(SLOTS, "PETG")
        with self.assertRaises(PrintJobError):
            select_ams_slot(SLOTS, "PLA", "blue")
        brown = select_ams_slot(
            [{"slot": "0", "material": "PLA", "color": "#C4A484", "remain_percent": 30, "empty": False}],
            "PLA",
            "brown",
        )
        self.assertEqual(brown["label"], "A1")

    def test_mapping_length_matches_project_filaments(self):
        self.assertEqual(ams_mapping_for(1, 2), [2])
        command = project_file_command("StarkCube.gcode.3mf", [2], "StarkCube")
        self.assertEqual(command["print"]["command"], "project_file")
        self.assertEqual(command["print"]["ams_mapping"], [2])
        self.assertEqual(command["print"]["url"], "brtc://emmc/StarkCube.gcode.3mf")
        self.assertTrue(command["print"]["use_ams"])
        usb_command = project_file_command("StarkCube.gcode.3mf", [2], "StarkCube", "udisk")
        self.assertEqual(usb_command["print"]["url"], "ftp:///StarkCube.gcode.3mf")

    def test_rejects_incompatible_nozzle_profile_and_printer_errors(self):
        job = {
            "machine": "Bambu Lab P2S 0.4 nozzle",
            "nozzle_mm": "0.4",
            "material": "PLA",
            "filament_count": 1,
        }
        snapshot = {
            "connected": True,
            "state": "IDLE",
            "nozzle_mm": "0.4",
            "print_error": 0,
            "hms": [],
            "ams_slots": SLOTS,
            "sdcard": True,
        }
        checked = validate_prepared_job(job, snapshot, "PLA", "red")
        self.assertEqual(checked["slot"]["label"], "A3")
        missing_usb = dict(snapshot, sdcard=False)
        checked_without_usb = validate_prepared_job(job, missing_usb, "PLA", "red")
        self.assertEqual(checked_without_usb["slot"]["label"], "A3")
        bad_nozzle = dict(snapshot, nozzle_mm="0.6")
        with self.assertRaises(PrintJobError):
            validate_prepared_job(job, bad_nozzle, "PLA")
        bad_profile = dict(job, machine="Bambu Lab P1S 0.4 nozzle")
        with self.assertRaises(PrintJobError):
            validate_prepared_job(bad_profile, snapshot, "PLA")
        errored = dict(snapshot, print_error=117456933)
        with self.assertRaises(PrintJobError):
            validate_prepared_job(job, errored, "PLA")
        notice = dict(snapshot, hms=["50331904:196608"])
        checked_notice = validate_prepared_job(job, notice, "PLA", "red")
        self.assertEqual(checked_notice["slot"]["label"], "A3")
        blocking = dict(snapshot, hms=["50331904:65537"])
        with self.assertRaises(PrintJobError):
            validate_prepared_job(job, blocking, "PLA")
        verify = dict(snapshot, hms=["83887360:65543"])
        self.assertEqual(hms_ecode("83887360:65543"), "0500-0500-0001-0007")
        self.assertIn("MQTT Command verification failed", describe_hms("83887360:65543"))
        with self.assertRaises(PrintJobError) as raised:
            validate_prepared_job(job, verify, "PLA", "red")
        self.assertIn("MQTT Command verification failed", str(raised.exception))
        checked_verify = validate_prepared_job(job, verify, "PLA", "red", allow_connect_handoff=True)
        self.assertEqual(checked_verify["slot"]["label"], "A3")
        same_nozzle = dict(job, nozzle_mm="0.40")
        validate_prepared_job(same_nozzle, snapshot, "PLA", "red")
        cancelled = dict(
            snapshot,
            state="FAILED",
            print_error=0,
            fail_reason=117473283,
            progress_percent=0,
            hms=["83952640:196610"],
        )
        self.assertTrue(cancelled_job_ready(cancelled))
        self.assertEqual(hms_ecode("83952640:196610"), "0501-0400-0003-0002")
        self.assertIn("maintenance reminder", describe_hms("83952640:196610"))
        self.assertIn("pull out the filament", describe_print_error(117473283))
        checked_cancelled = validate_prepared_job(job, cancelled, "PLA", "red")
        self.assertEqual(checked_cancelled["slot"]["label"], "A3")
        cancelled_code = dict(snapshot, state="FAILED", print_error=50348044, progress_percent=0)
        self.assertEqual(validate_prepared_job(job, cancelled_code, "PLA", "red")["slot"]["label"], "A3")
        genuine = dict(snapshot, state="FAILED", print_error=117473283, progress_percent=0)
        with self.assertRaises(PrintJobError) as failed:
            validate_prepared_job(job, genuine, "PLA")
        self.assertIn("pull out the filament", str(failed.exception))
        busy_failed = dict(snapshot, state="FAILED", print_error=0, progress_percent=12)
        with self.assertRaises(PrintJobError):
            validate_prepared_job(job, busy_failed, "PLA")
        self.assertEqual(job_outcome(cancelled), "cancelled")
        self.assertEqual(job_outcome(genuine), "failed")
        self.assertEqual(job_outcome(busy_failed), "failed")
        self.assertFalse(cancelled_job_ready(genuine))
        self.assertFalse(cancelled_job_ready(busy_failed))

    def test_upload_errors_keep_the_printer_response(self):
        message = describe_upload_error(Exception("553 Could not create file."), sdcard=False)
        self.assertIn("553 Could not create file", message)
        self.assertIn("USB", message)
        self.assertNotIn("could not be uploaded to the printer", message.lower())

    @unittest.skipUnless(
        Path("projects/print/jobs/StarkCube-v004/sliced.gcode.3mf").is_file(),
        "P2S StarkCube slice is missing",
    )
    def test_prepare_and_held_start_use_simulated_transport(self):
        source = Path("projects/print/jobs/StarkCube-v004")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            job = root / "projects" / "print" / "jobs" / "StarkCube-v004"
            job.mkdir(parents=True)
            shutil.copy(source / "sliced.gcode.3mf", job / "sliced.gcode.3mf")
            summary = json.loads((source / "summary.json").read_text(encoding="utf-8"))
            (job / "summary.json").write_text(json.dumps(summary), encoding="utf-8")
            exports = root / "projects" / "blender" / "exports"
            exports.mkdir(parents=True)
            cube = Path("projects/blender/exports/StarkCube.stl")
            if cube.is_file():
                shutil.copy(cube, exports / "StarkCube.stl")
            parsed = read_slice_job(job)
            self.assertEqual(parsed["filament_count"], 1)
            self.assertIn("P2S", parsed["machine"])
            agent = PrintAgent(project_root=root)
            agent.grant()
            agent.last_slice = {"job": "StarkCube-v004", "source": "StarkCube.stl", "material": "PLA"}
            agent.transport = FakeTransport({
                "connected": True,
                "state": "IDLE",
                "nozzle_mm": "0.4",
                "print_error": 0,
                "hms": [],
                "ams_slots": SLOTS,
                "sdcard": True,
                "progress_percent": 0,
                "time_remaining_min": 0,
                "layer_num": 0,
                "total_layer_num": 200,
            })
            prepared = agent.prepare_print("PLA", "red", "A3")
            self.assertIsNotNone(prepared, agent.last_error)
            self.assertEqual(prepared["slot"]["label"], "A3")
            self.assertTrue(prepared["uploaded"])
            self.assertEqual(len(agent.transport.uploads), 1)
            self.assertTrue(agent.transport.uploads[0].endswith(".gcode.3mf"))
            self.assertIsNone(agent.prepare_print("PLA", "red", "A1"))
            self.assertIn("A1", agent.last_error)
            prepared = agent.prepare_print("PLA", "red", "A3")
            self.assertIsNotNone(prepared, agent.last_error)
            self.assertEqual(prepared["ams_mapping"], [2])
            self.assertEqual(prepared["slot"]["label"], "A3")
            self.assertTrue(prepared.get("filament_colour"))
            self.assertEqual(prepared.get("bed_type"), "Textured PEI Plate")
            self.assertIsNone(agent.start_print())
            self.assertIn("approval", agent.last_error)
            self.assertEqual(agent.transport.commands, [])
            agent.approve_start()
            with patch("bambu_connect.HANDOFF_DIR", root / "handoff"):
                started = agent.start_print()
            self.assertIsNotNone(started, agent.last_error)
            self.assertFalse(started.get("started"))
            self.assertEqual(started["connect_handoff"]["kind"], "import")
            self.assertIn("bambu-connect://import-file?", started["connect_handoff"]["url"])
            self.assertTrue(str(started["connect_handoff"]["name"]).endswith(".gcode.3mf"))
            handoff_path = Path(started["connect_handoff"]["path"])
            self.assertEqual(handoff_path.parent, (root / "handoff").resolve())
            with zipfile.ZipFile(handoff_path) as packed:
                ElementTree.fromstring(packed.read("Metadata/model_settings.config"))
            self.assertEqual(agent.transport.commands, [])
            agent.transport._snapshot["state"] = "RUNNING"
            paused = agent.pause_print()
            self.assertEqual(paused["kind"], "open")
            self.assertEqual(paused["command"], "pause")
            agent.transport._snapshot["state"] = "PAUSE"
            resumed = agent.resume_print()
            self.assertEqual(resumed["command"], "resume")
            agent.transport._snapshot["state"] = "RUNNING"
            stopped = agent.cancel_print()
            self.assertEqual(stopped["command"], "stop")
            self.assertEqual(agent.transport.commands, [])

    def test_connect_handoff_does_not_publish_unsigned_mqtt(self):
        root = Path(tempfile.mkdtemp())
        job = root / "projects" / "print" / "jobs" / "CalibrationCube"
        job.mkdir(parents=True)
        archive = job / "sliced.gcode.3mf"
        archive.write_bytes(b"slice")
        agent = PrintAgent(project_root=root)
        agent.grant()
        agent.transport = FakeTransport({
            "connected": True,
            "state": "IDLE",
            "nozzle_mm": "0.4",
            "print_error": 0,
            "hms": ["83887360:65543"],
            "ams_slots": SLOTS,
            "sdcard": False,
        }, reject_unsigned=True)
        agent.prepared = {
            "uploaded": True,
            "archive": str(archive),
            "remote_name": "CalibrationCube.gcode.3mf",
            "ams_mapping": [2],
            "machine": "Bambu Lab P2S 0.4 nozzle",
            "nozzle_mm": "0.4",
            "material": "PLA",
            "colour": "red",
            "source": "CalibrationCube.stl",
            "storage": "emmc",
            "job": "CalibrationCube",
        }
        self.assertIsNone(agent.start_print())
        self.assertIn("approval", agent.last_error)
        agent.approve_start()
        with patch("bambu_connect.HANDOFF_DIR", root / "handoff"):
            started = agent.start_print()
        self.assertIsNotNone(started, agent.last_error)
        self.assertFalse(started.get("started"))
        self.assertEqual(agent.transport.commands, [])
        self.assertEqual(agent.transport._snapshot["state"], "IDLE")
        stopped = agent.cancel_print()
        self.assertEqual(stopped["kind"], "open")
        self.assertEqual(agent.transport.commands, [])


if __name__ == "__main__":
    unittest.main()
