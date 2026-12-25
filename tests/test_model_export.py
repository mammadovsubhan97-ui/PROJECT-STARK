import os
import tempfile
import unittest
from pathlib import Path

from folder_store import FolderStore
from model_export import (
    EXPORT_ALIAS,
    ModelExportError,
    copy_export,
    create_export_folder,
    export_folder_path,
    folder_is_approved,
    latest_export,
    next_versioned_name,
)
from path_guard import PathAccessError


class ModelExportTests(unittest.TestCase):
    def _project(self, tmp):
        root = Path(tmp) / "project"
        lab = root / "projects" / "lab" / "exports"
        blender = root / "projects" / "blender" / "exports"
        lab.mkdir(parents=True)
        blender.mkdir(parents=True)
        home = Path(tmp) / "home"
        (home / "Downloads").mkdir(parents=True)
        return root, home, lab, blender

    def test_folder_is_not_created_before_approval_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            _root, home, _lab, _blender = self._project(tmp)
            folder = export_folder_path(home)
            self.assertFalse(folder.exists())
            store = FolderStore(Path(tmp) / "aliases.json")
            self.assertFalse(folder_is_approved(store, home))

    def test_copy_keeps_existing_files_and_versions_the_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, home, lab, _blender = self._project(tmp)
            source = lab / "plate-v007.stl"
            source.write_bytes(b"solid-one")
            create_export_folder(home)
            first = copy_export(source, root, home)
            second = copy_export(source, root, home)
            self.assertEqual(first["name"], "plate-v007.stl")
            self.assertEqual(second["name"], "plate-v007-v002.stl")
            folder = home / "Downloads" / "JARVIS Models"
            self.assertEqual((folder / "plate-v007.stl").read_bytes(), b"solid-one")
            self.assertEqual((folder / "plate-v007-v002.stl").read_bytes(), b"solid-one")
            self.assertTrue(source.is_file())

    def test_internal_history_is_not_moved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, home, lab, blender = self._project(tmp)
            cad = lab / "plate-v007.stl"
            blend = blender / "StarkCube.stl"
            cad.write_bytes(b"cad")
            blend.write_bytes(b"mesh")
            versions = root / "projects" / "lab" / "plate" / "versions"
            versions.mkdir(parents=True)
            history = versions / "v007.stl"
            history.write_bytes(b"history")
            create_export_folder(home)
            copy_export(cad, root, home)
            copy_export(blend, root, home, "StarkCube.stl")
            self.assertEqual(history.read_bytes(), b"history")
            self.assertEqual(cad.read_bytes(), b"cad")
            self.assertEqual(blend.read_bytes(), b"mesh")

    def test_paths_outside_the_project_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, home, _lab, _blender = self._project(tmp)
            outsider = Path(tmp) / "secret.stl"
            outsider.write_bytes(b"no")
            create_export_folder(home)
            with self.assertRaises(ModelExportError):
                copy_export(outsider, root, home)
            with self.assertRaises(ModelExportError):
                next_versioned_name(home / "Downloads" / "JARVIS Models", "../escape.stl")

    def test_symlink_export_folder_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, home, lab, _blender = self._project(tmp)
            source = lab / "plate-v001.stl"
            source.write_bytes(b"cad")
            outside = Path(tmp) / "outside"
            outside.mkdir()
            os.symlink(outside, home / "Downloads" / "JARVIS Models")
            with self.assertRaises((ModelExportError, PathAccessError)):
                copy_export(source, root, home)
            self.assertEqual(list(outside.iterdir()), [])

    def test_latest_export_ignores_other_files_and_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            _root, home, _lab, _blender = self._project(tmp)
            folder = create_export_folder(home)
            older = folder / "plate-v001.stl"
            newer = folder / "StarkCube.blend"
            older.write_bytes(b"old")
            newer.write_bytes(b"new")
            (folder / "notes.txt").write_text("no", encoding="utf-8")
            os.symlink(older, folder / "linked.stl")
            os.utime(older, (1, 1))
            os.utime(newer, (2, 2))
            latest = latest_export(home)
            self.assertEqual(latest["name"], "StarkCube.blend")

    def test_approved_alias_must_match_the_downloads_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            _root, home, _lab, _blender = self._project(tmp)
            folder = create_export_folder(home)
            store = FolderStore(Path(tmp) / "aliases.json")
            store.approve(EXPORT_ALIAS, str(folder))
            self.assertTrue(folder_is_approved(store, home))
            store.approve(EXPORT_ALIAS, str(home / "Downloads"))
            self.assertFalse(folder_is_approved(store, home))


if __name__ == "__main__":
    unittest.main()
