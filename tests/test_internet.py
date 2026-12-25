import unittest

from internet_search import (
    confirmed_media_url,
    extract_videos,
    google_search_url,
    match_title,
    position_request,
    youtube_search_url,
    youtube_watch_url,
)
from personality import SYSTEM_INSTRUCTION

PAGE = """
{"videoRenderer":{"videoId":"dQw4w9WgXcQ","title":{"runs":[{"text":"Piano lesson"}]}}}
{"videoRenderer":{"videoId":"abcdefghijk","title":{"runs":[{"text":"東京ジャズ"}]}}}
{"videoRenderer":{"videoId":"zzzzzzzzzzz","title":{"runs":[{"text":"Piano lesson"}]}}}
{"compactVideoRenderer":{"videoId":"shouldskip11","title":{"runs":[{"text":"Ignored"}]}}}
"""


class InternetSearchTests(unittest.TestCase):
    def test_search_addresses_are_exact_and_keep_other_languages(self):
        google = google_search_url("東京 ジャズ")
        youtube = youtube_search_url("café music")
        self.assertEqual(confirmed_media_url("google-search", google), google)
        self.assertEqual(confirmed_media_url("youtube-search", youtube), youtube)
        self.assertIn("%E6%9D%B1%E4%BA%AC", google)
        self.assertIn("caf%C3%A9", youtube)
        self.assertEqual(google_search_url(""), "")
        self.assertEqual(google_search_url("drop table\nusers"), "")
        self.assertEqual(confirmed_media_url("google-search", "https://www.google.com/search?q=piano&btnI=1"), "")
        self.assertEqual(confirmed_media_url("youtube-video", "https://evil.example/watch?v=dQw4w9WgXcQ"), "")
        self.assertEqual(youtube_watch_url("dQw4w9WgXcQ"), "https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        self.assertEqual(youtube_watch_url("short"), "")

    def test_only_a_unique_verified_title_can_be_selected(self):
        videos = extract_videos(PAGE)
        self.assertEqual([item["id"] for item in videos], ["dQw4w9WgXcQ", "abcdefghijk", "zzzzzzzzzzz"])
        self.assertEqual(videos[1]["title"], "東京ジャズ")
        self.assertEqual(match_title(videos, "東京ジャズ")["id"], "abcdefghijk")
        self.assertEqual(match_title(videos, "Piano lesson"), "ambiguous")
        self.assertIsNone(match_title(videos, "first"))
        self.assertIsNone(match_title(videos, "the second video"))
        self.assertTrue(position_request("2nd result"))
        self.assertIsNone(match_title(videos, "a song I imagine"))

    def test_the_instruction_keeps_search_away_from_the_browser_agent(self):
        self.assertIn("search_google", SYSTEM_INSTRUCTION)
        self.assertIn("search_youtube", SYSTEM_INSTRUCTION)
        self.assertIn("play_youtube_video", SYSTEM_INSTRUCTION)
        self.assertIn("run_web_agent", SYSTEM_INSTRUCTION)
        self.assertIn("playing", SYSTEM_INSTRUCTION)


if __name__ == "__main__":
    unittest.main()
