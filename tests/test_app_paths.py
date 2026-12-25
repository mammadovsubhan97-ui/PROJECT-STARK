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


if __name__ == "__main__":
    unittest.main()
