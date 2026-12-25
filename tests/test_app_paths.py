import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app_paths


class AppPathTests(unittest.TestCase):
    def test_development_paths_stay_beside_the_backend(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("JARVIS_DATA_DIR", None)
            self.assertEqual(app_paths.settings_path(), app_paths.BACKEND_DIR / "settings.json")
            self.assertEqual(app_paths.memory_db_path(), app_paths.BACKEND_DIR / "memory" / "jarvis.sqlite")
            self.assertEqual(app_paths.projects_root(), app_paths.REPO_ROOT)

    def test_packaged_paths_use_the_owner_data_directory(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.dict(os.environ, {"JARVIS_DATA_DIR": folder, "JARVIS_PACKAGED": "1"}):
                self.assertEqual(app_paths.settings_path(), Path(folder) / "settings.json")
                self.assertEqual(app_paths.projects_root(), Path(folder))
                self.assertTrue(app_paths.packaged())

    def test_isolated_launch_does_not_share_browser_profiles(self):
        import browser_driver

        shared = Path.home() / "Library" / "Caches" / "JARVIS Beta"
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("JARVIS_CACHE_DIR", None)
            self.assertEqual(browser_driver.authorized_profile_dir(), shared / "chrome-authorized")
        with patch.dict(os.environ, {"JARVIS_CACHE_DIR": "/tmp/jarvis-test-caches"}):
            self.assertEqual(browser_driver.authorized_profile_dir(), Path("/tmp/jarvis-test-caches/chrome-authorized"))
            self.assertEqual(browser_driver.isolated_profile_dir(), Path("/tmp/jarvis-test-caches/chrome-isolated"))

    def test_the_key_file_is_never_searched_for_in_parent_folders(self):
        source = (app_paths.BACKEND_DIR / "web_agent.py").read_text(encoding="utf-8")
        self.assertIn("load_dotenv(env_path())", source)
        self.assertNotIn("load_dotenv()", source)

    def test_no_installed_copy_can_be_edited_by_the_coding_lab(self):
        from code_edit import protected_target

        for folder in (Path("/Applications"), Path.home() / "Applications"):
            for name in ("JARVIS.app", "JARVIS Beta.app"):
                self.assertTrue(protected_target(folder / name / "Contents" / "Resources" / "backend" / "server.py"))


if __name__ == "__main__":
    unittest.main()
