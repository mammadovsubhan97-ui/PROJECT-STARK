import unittest

from api_key import select_gemini_key


class ApiKeySelectionTests(unittest.TestCase):
    def test_file_replaces_a_different_process_key(self):
        key, source = select_gemini_key("file-key", "old-process-key")
        self.assertEqual(key, "file-key")
        self.assertEqual(source, "file_overrides_environment")

    def test_file_is_used_when_it_matches_the_environment(self):
        key, source = select_gemini_key("same-key", "same-key")
        self.assertEqual(key, "same-key")
        self.assertEqual(source, "file")

    def test_environment_is_used_only_when_the_file_is_empty(self):
        key, source = select_gemini_key("", "env-key")
        self.assertEqual(key, "env-key")
        self.assertEqual(source, "environment")

    def test_missing_key_is_reported_without_a_value(self):
        key, source = select_gemini_key(None, "  ")
        self.assertEqual(key, "")
        self.assertEqual(source, "missing")


if __name__ == "__main__":
    unittest.main()
