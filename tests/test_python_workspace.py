import tempfile
import unittest
from pathlib import Path

from path_guard import PathAccessError
from project_manager import ProjectManager
from python_workspace import (
    WRITE_PYTHON_TOOL,
    allocate_name,
    checked_code,
    safe_python_name,
    save_python,
    workspace_root,
)


class PythonWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = workspace_root(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_the_tool_asks_for_a_name_and_the_complete_code(self):
        self.assertEqual(WRITE_PYTHON_TOOL["name"], "write_python_file")
        self.assertEqual(WRITE_PYTHON_TOOL["parameters"]["required"], ["name", "code"])
        self.assertIn("Do not run", WRITE_PYTHON_TOOL["description"])
        self.assertIn("no Coding Lab project is active", WRITE_PYTHON_TOOL["description"])
        self.assertIn("code_propose", WRITE_PYTHON_TOOL["description"])

    def test_a_saved_file_survives_a_new_project_manager(self):
        saved = save_python(self.root, "circle_area.py", "print(3.14 * 2 * 2)\n")
        self.assertTrue(saved.is_file())
        ProjectManager(self.tmp.name)
        again = workspace_root(self.tmp.name)
        kept = again / "circle_area.py"
        self.assertTrue(kept.is_file())
        self.assertEqual(kept.read_text(encoding="utf-8"), "print(3.14 * 2 * 2)\n")

    def test_paths_secrets_and_overwrite_are_refused(self):
        with self.assertRaises(ValueError):
            safe_python_name("../escape.py")
        with self.assertRaises(ValueError):
            safe_python_name("notes.txt")
        with self.assertRaises(ValueError):
            checked_code("api_key = 'AIzaSyDUMMYKEY1234567890'")
        save_python(self.root, "circle_area.py", "print(1)\n")
        self.assertEqual(allocate_name(self.root, "circle_area.py"), "circle_area_2.py")
        with self.assertRaises(PathAccessError):
            save_python(self.root, "circle_area.py", "print(2)\n")
        self.assertEqual((self.root / "circle_area.py").read_text(encoding="utf-8"), "print(1)\n")


if __name__ == "__main__":
    unittest.main()
