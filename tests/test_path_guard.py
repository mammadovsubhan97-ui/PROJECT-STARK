import os
import tempfile
import unittest
from pathlib import Path

from path_guard import PathAccessError, confine, list_directory


class PathGuardTests(unittest.TestCase):
    def test_relative_path_stays_inside_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            resolved = confine(root, "notes/design.txt")
            self.assertEqual(resolved, (root / "notes" / "design.txt").resolve())

    def test_parent_traversal_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "project"
            root.mkdir()
            with self.assertRaises(PathAccessError):
                confine(root, "../secret.txt")

    def test_absolute_path_outside_project_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "project"
            root.mkdir()
            with self.assertRaises(PathAccessError):
                confine(root, "/etc/passwd")

    def test_symlink_escape_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "project"
            outside = base / "outside"
            root.mkdir()
            outside.mkdir()
            secret = outside / "secret.txt"
            secret.write_text("nope", encoding="utf-8")
            link = root / "leak"
            os.symlink(outside, link)
            with self.assertRaises(PathAccessError):
                confine(root, "leak/secret.txt")

    def test_directory_listing_skips_symlinks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "real.txt").write_text("ok", encoding="utf-8")
            os.symlink(root / "real.txt", root / "alias.txt")
            self.assertEqual(list_directory(root), ["real.txt"])

    def test_null_byte_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(PathAccessError):
                confine(tmp, "bad\x00name")


if __name__ == "__main__":
    unittest.main()
