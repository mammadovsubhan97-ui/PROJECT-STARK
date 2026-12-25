import tempfile
import unittest
import uuid
import zipfile
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from xml.etree import ElementTree

from unittest.mock import patch

from bambu_connect import (
    BambuConnectError,
    confined_job_archive,
    connect_display_name,
    import_file_url,
    import_handoff,
    launch_handoff,
    open_handoff,
    prepare_connect_archive,
    repair_model_settings_xml,
)


BROKEN_MODEL_SETTINGS = """<?xml version="1.0" encoding="UTF-8"?>
<config>
  <object id="2">
    <metadata key="name" value="CalibrationCube.stl"/>
    <metadata key="compatible_printers" value=""Bambu Lab P2S 0.4 nozzle""/>
    <metadata key="print_extruder_variant" value=""Direct Drive Standard";"Direct Drive High Flow""/>
  </object>
  <plate>
    <metadata key="plater_id" value="1"/>
    <metadata key="gcode_file" value="Metadata/plate_1.gcode"/>
    <metadata key="thumbnail_file" value="Metadata/plate_1.png"/>
  </plate>
</config>
"""


def _write_cli_archive(path: Path) -> None:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types></Types>")
        archive.writestr("Metadata/slice_info.config", "<config></config>")
        archive.writestr("Metadata/project_settings.config", '{"printer_model":"Bambu Lab P2S"}')
        archive.writestr("Metadata/model_settings.config", BROKEN_MODEL_SETTINGS)
        archive.writestr("Metadata/plate_1.gcode", "; gcode")


class BambuConnectTests(unittest.TestCase):
    def test_import_file_url_uses_the_official_scheme(self):
        url = import_file_url(Path("/tmp/cube.gcode.3mf"), "CalibrationCube")
        parsed = urlparse(url)
        self.assertEqual(parsed.scheme, "bambu-connect")
        self.assertEqual(parsed.netloc, "import-file")
        query = parse_qs(parsed.query)
        self.assertEqual(query["path"], ["/tmp/cube.gcode.3mf"])
        self.assertEqual(query["name"], ["CalibrationCube.gcode.3mf"])
        self.assertEqual(query["version"], ["1.0.0"])

    def test_display_name_uses_a_3mf_filename(self):
        archive = Path("/tmp/sliced.gcode.3mf")
        self.assertEqual(connect_display_name("CalibrationCube.stl", archive), "CalibrationCube.gcode.3mf")
        self.assertEqual(connect_display_name("CalibrationCube-v002", archive), "CalibrationCube-v002.gcode.3mf")

    def test_cli_model_settings_become_well_formed_xml(self):
        with self.assertRaises(ElementTree.ParseError):
            ElementTree.fromstring(BROKEN_MODEL_SETTINGS)
        repaired = repair_model_settings_xml(BROKEN_MODEL_SETTINGS)
        root = ElementTree.fromstring(repaired)
        values = {
            item.get("key"): item.get("value")
            for item in root.findall("./object/metadata")
        }
        self.assertEqual(values["compatible_printers"], '"Bambu Lab P2S 0.4 nozzle"')
        self.assertEqual(
            values["print_extruder_variant"],
            '"Direct Drive Standard";"Direct Drive High Flow"',
        )

    def test_handoff_refuses_files_outside_print_jobs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            job = root / "projects" / "print" / "jobs" / "CalibrationCube"
            job.mkdir(parents=True)
            archive = job / "sliced.gcode.3mf"
            archive.write_bytes(b"slice")
            outsider = root / "secret.gcode.3mf"
            outsider.write_bytes(b"no")
            self.assertEqual(confined_job_archive(root, archive), archive.resolve())
            with self.assertRaises(BambuConnectError):
                confined_job_archive(root, outsider)
            handoff_dir = root / "handoff"
            with patch("bambu_connect.HANDOFF_DIR", handoff_dir):
                handoff = import_handoff(root, archive, "CalibrationCube.stl")
            self.assertEqual(handoff["kind"], "import")
            self.assertFalse(handoff["started"])
            self.assertIn("bambu-connect://import-file?", handoff["url"])
            self.assertEqual(handoff["name"], "CalibrationCube.gcode.3mf")
            self.assertTrue(Path(handoff["path"]).is_file())
            self.assertEqual(Path(handoff["path"]).parent, handoff_dir.resolve())
            self.assertNotEqual(Path(handoff["path"]), archive.resolve())

    def test_handoff_repairs_cli_xml_for_connect(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            job = root / "projects" / "print" / "jobs" / "CalibrationCube-v002"
            job.mkdir(parents=True)
            archive = job / "sliced.gcode.3mf"
            _write_cli_archive(archive)
            with zipfile.ZipFile(archive) as packed:
                original = packed.read("Metadata/model_settings.config")
            with self.assertRaises(ElementTree.ParseError):
                ElementTree.fromstring(original)
            handoff_dir = root / "handoff"
            with patch("bambu_connect.HANDOFF_DIR", handoff_dir):
                prepared = prepare_connect_archive(archive)
            with zipfile.ZipFile(prepared) as packed:
                repaired = packed.read("Metadata/model_settings.config")
                self.assertIn("Metadata/plate_1.gcode", packed.namelist())
            ElementTree.fromstring(repaired)
            self.assertIn(b"&quot;Bambu Lab P2S 0.4 nozzle&quot;", repaired)
            with zipfile.ZipFile(archive) as packed:
                self.assertEqual(packed.read("Metadata/model_settings.config"), original)

    def test_launch_opens_connect_once_for_the_same_handoff(self):
        handoff = {
            "id": "same",
            "kind": "import",
            "url": f"bambu-connect://import-file?path=%2Ftmp%2Fcube-{uuid.uuid4().hex}.gcode.3mf&name=Cube&version=1.0.0",
            "started": False,
        }
        with patch("bambu_connect.subprocess.run") as run:
            first = launch_handoff(dict(handoff))
            second = launch_handoff(dict(handoff))
        self.assertEqual(run.call_count, 1)
        self.assertFalse(first["started"])
        self.assertTrue(first["opened"])
        self.assertFalse(first["duplicate"])
        self.assertTrue(second["duplicate"])
        self.assertEqual(run.call_args[0][0][0], "/usr/bin/open")
        self.assertTrue(str(run.call_args[0][0][1]).startswith("bambu-connect://import-file?"))

    def test_open_handoff_does_not_import_a_file(self):
        handoff = open_handoff()
        self.assertEqual(handoff["kind"], "open")
        self.assertFalse(handoff["started"])
        self.assertNotIn("url", handoff)


if __name__ == "__main__":
    unittest.main()
