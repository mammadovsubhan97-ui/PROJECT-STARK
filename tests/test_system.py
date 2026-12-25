import os
import stat
import tempfile
import unittest
from pathlib import Path

from file_access import (
    alias_memory_text,
    describe_matches,
    document_allowed,
    file_kind,
    find_matches,
    resolve_registration,
    select_document,
)
from folder_store import FolderStore
from memory_db import MemoryStore
from personality import SYSTEM_INSTRUCTION
from system_status import parse_battery, parse_cpu, parse_memory, parse_volume, plan_volume, system_speech


class FileAccessTests(unittest.TestCase):
    def test_only_documents_can_be_opened(self):
        self.assertTrue(document_allowed("notes.pdf"))
        self.assertTrue(document_allowed("photo.JPG"))
        for blocked in ("run.sh", "setup.dmg", "App.app", "script.py", "page.html", "notes.pdf.exe"):
            self.assertFalse(document_allowed(blocked), blocked)

    def test_an_executable_document_name_is_still_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "notes.pdf"
            path.write_text("hello", encoding="utf-8")
            path.chmod(path.stat().st_mode | stat.S_IXUSR)
            self.assertEqual(file_kind(path), "executable")

    def test_registration_stays_inside_a_built_in_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            school = home / "Desktop" / "School"
            school.mkdir(parents=True)
            (home / "Documents").mkdir()
            outside = home / "elsewhere"
            outside.mkdir()
            os.symlink(outside, home / "Desktop" / "leak")
            good = resolve_registration("homework folder", "Desktop", "School", str(home))
            self.assertTrue(good["ok"])
            self.assertEqual(good["path"], school.resolve())
            self.assertNotIn(str(home), alias_memory_text(good["alias"]))
            self.assertFalse(resolve_registration("homework", "Desktop", "../elsewhere", str(home))["ok"])
            self.assertFalse(resolve_registration("homework", "Desktop", "leak", str(home))["ok"])
            self.assertFalse(resolve_registration("desktop", "Desktop", "School", str(home))["ok"])

    def test_search_reports_every_match_and_skips_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "report.pdf").write_text("a", encoding="utf-8")
            (root / "report-final.pdf").write_text("b", encoding="utf-8")
            outside = root / "outside"
            outside.mkdir()
            (outside / "secret.pdf").write_text("no", encoding="utf-8")
            os.symlink(outside / "secret.pdf", root / "linked.pdf")
            nested = root / "more"
            nested.mkdir()
            (nested / "report.pdf").write_text("c", encoding="utf-8")
            matches, overflow = find_matches([("homework", root)], "report")
            self.assertFalse(overflow)
            self.assertEqual(sum(1 for item in matches if item["name"] == "report.pdf"), 2)
            self.assertTrue(any(item["name"] == "report-final.pdf" for item in matches))
            self.assertNotIn("/", describe_matches(matches, False))
            chosen = select_document(root, "report")
            self.assertEqual(chosen["code"], "ambiguous")
            only = select_document(root, "report-final")
            self.assertEqual(only["code"], "one")
            self.assertEqual(only["paths"][0].name, "report-final.pdf")

    def test_aliases_round_trip_without_putting_the_path_in_memory(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = FolderStore(Path(tmp) / "aliases.json")
            memory = MemoryStore(Path(tmp) / "jarvis.sqlite")
            text = alias_memory_text("Python projects")
            saved = memory.remember_exact(text)
            store.approve("Python projects", str(Path(tmp) / "projects"), saved["id"])
            self.assertEqual(store.labels(), ["Python projects"])
            self.assertNotIn(tmp, text)
            self.assertNotIn(tmp, " ".join(item["content"] for item in memory.search_local("folder", status="active")))
            removed = store.revoke("python projects")
            memory.forget_by_id(removed["memory_id"])
            self.assertEqual(store.labels(), [])
            memory.close()


class SystemStatusTests(unittest.TestCase):
    def test_relative_volume_is_applied_to_the_current_value(self):
        self.assertEqual(plan_volume(40, delta=10), 50)
        self.assertEqual(plan_volume(15, delta=-10), 5)
        self.assertEqual(plan_volume(95, delta=10), 100)
        self.assertEqual(plan_volume(40, level=25), 25)
        self.assertIsNone(plan_volume(40, level=25, delta=10))
        self.assertIsNone(plan_volume(40, level=140))
        self.assertIsNone(plan_volume(40, delta=0))

    def test_battery_cpu_and_memory_parsers_use_the_sample(self):
        battery = parse_battery("Now drawing from 'AC Power'\n -InternalBattery-0 87%; charging;")
        self.assertEqual(battery["percent"], 87)
        self.assertTrue(battery["charging"])
        self.assertIsNone(parse_battery("no battery here"))
        self.assertEqual(parse_cpu("CPU usage: 8.0% user, 4.0% sys, 88.0% idle\nCPU usage: 10.0% user, 5.0% sys, 85.0% idle"), 15)
        memory = parse_memory(
            "Pages active: 100.\nPages wired down: 50.\nPages occupied by compressor: 50.\n",
            total_bytes=400 * 16384,
            page_size=16384,
        )
        self.assertEqual(memory["percent"], 50)
        volume = parse_volume("32,false")
        self.assertEqual(volume, {"level": 32, "muted": False})
        speech = system_speech(battery, {"free_gb": 12.5, "total_gb": 500.0}, 15, memory)
        self.assertIn("87", speech)
        self.assertIn("12.5", speech)
        self.assertNotIn("/Users", speech)

    def test_the_instruction_mentions_the_new_tools_and_untrusted_documents(self):
        for name in ("open_folder", "open_file", "find_file", "set_volume", "get_battery_status", "get_system_information"):
            self.assertIn(name, SYSTEM_INSTRUCTION)
        self.assertIn("document", SYSTEM_INSTRUCTION.lower())


if __name__ == "__main__":
    unittest.main()
