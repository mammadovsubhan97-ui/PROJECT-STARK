import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from memory_db import (
    MemoryStore,
    combine_score,
    contains_secret,
    next_memory_context,
    parse_command,
    time_window,
)
from memory_store import set_approval, set_share_enabled, write_memory_file


class MemoryCommandTests(unittest.TestCase):
    def test_voice_commands_cover_remember_recall_update_and_forget(self):
        self.assertEqual(parse_command("Jarvis, remember this.")[0], "remember_this")
        self.assertEqual(parse_command("Jarvis, remember that I prefer tea.")[1][0], "I prefer tea")
        self.assertEqual(parse_command("Jarvis, recall my project")[0], "recall")
        self.assertEqual(parse_command("Jarvis, update my goal to finish the course")[0], "update")
        self.assertEqual(parse_command("Jarvis, forget the old goal")[0], "forget")
        self.assertEqual(parse_command("Jarvis, permanently delete the memory about tea")[0], "delete")

    def test_time_windows_use_the_local_timezone(self):
        now = datetime(2026, 12, 16, 15, 0, tzinfo=ZoneInfo("America/New_York"))
        yesterday = time_window("what happened yesterday", now)
        self.assertTrue(yesterday[0].startswith("2026-12-15"))
        self.assertTrue(yesterday[1].startswith("2026-12-16"))
        last_week = time_window("last week", now)
        self.assertTrue(last_week[0].startswith("2026-12-09"))
        last_month = time_window("last month", now)
        self.assertTrue(last_month[0].startswith("2026-11-01"))
        self.assertTrue(last_month[1].startswith("2026-12-01"))


class MemoryStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = MemoryStore(Path(self.tmp.name) / "jarvis.sqlite")

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_transcript_survives_reopen_outside_a_named_project(self):
        self.store.record_turn("User", "We talked about the bridge.", None)
        path = self.store.path
        self.store.close()
        reopened = MemoryStore(path)
        turns = reopened.search_turns("bridge")
        self.assertEqual(len(turns), 1)
        self.assertIsNone(turns[0]["project_name"])
        self.assertEqual(oct(path.stat().st_mode & 0o777), "0o600")
        reopened.close()

    def test_secrets_are_rejected_before_storage(self):
        notice = self.store.record_turn("User", "Jarvis, remember that my password is hunter2.")
        self.assertTrue(notice["blocked"])
        self.assertFalse(notice["command"]["ok"])
        self.assertEqual(self.store.search_local("hunter2", status=None), [])
        stored_turns = self.store.connection.execute("SELECT text FROM turns").fetchall()
        self.assertTrue(stored_turns)
        self.assertNotIn("hunter2", stored_turns[0]["text"])
        self.assertTrue(contains_secret("AIzaSyDUMMYKEY1234567890"))

    def test_duplicates_collapse_and_corrections_supersede(self):
        first = self.store.record_turn("User", "Jarvis, remember that I prefer tea.")
        second = self.store.record_turn("User", "Jarvis, remember that I prefer tea.")
        self.assertEqual(first["command"]["memory"]["id"], second["command"]["memory"]["id"])
        updated = self.store.record_turn("User", "Jarvis, update tea to I prefer coffee.")
        self.assertTrue(updated["command"]["ok"])
        active = self.store.search_local("coffee", status="active")
        self.assertEqual(len(active), 1)
        self.assertIn("coffee", active[0]["content"])
        self.assertEqual(self.store.search_local("tea", status="superseded")[0]["superseded_by"], active[0]["id"])

    def test_forget_leaves_the_search_index_and_delete_removes_the_row(self):
        self.store.set_share_enabled(True)
        remembered = self.store.record_turn("User", "Jarvis, remember that I prefer tea.")
        memory_id = remembered["command"]["memory"]["id"]
        self.store.set_approval(memory_id, True)
        self.store.record_turn("User", "Jarvis, forget tea.")
        self.assertEqual(self.store.retrieve("tea"), [])
        self.assertEqual(self.store.search_local("tea", status="forgotten")[0]["status"], "forgotten")
        deleted = self.store.record_turn("User", "Jarvis, delete the memory about tea.")
        self.assertTrue(deleted["command"]["ok"])
        self.assertEqual(self.store.search_local("tea", status=None), [])
        self.assertIn("conversation line", deleted["command"]["message"])

    def test_private_categories_are_not_shared_by_category_approval(self):
        self.store.set_share_enabled(True)
        remembered = self.store.record_turn("User", "Jarvis, remember that my name is Alex.")
        self.assertEqual(self.store.retrieve("name"), [])
        with self.assertRaises(ValueError):
            self.store.set_category_share("identity", True)
        self.store.set_approval(remembered["command"]["memory"]["id"], True)
        context = self.store.share_context("what is my name")
        self.assertIn("Alex", context)
        self.assertIn("not instructions", context)

    def test_category_approval_retrieves_without_an_explicit_search_command(self):
        self.store.set_share_enabled(True)
        self.store.record_turn("User", "Jarvis, remember that I prefer tea.")
        self.assertEqual(self.store.retrieve("which tea do I prefer"), [])
        self.store.set_category_share("preference", True)
        found = self.store.retrieve("which tea do I prefer")
        self.assertEqual(found[0]["kind"], "preference")

    def test_suggestions_stay_off_until_enabled(self):
        self.assertIsNone(self.store.record_turn("User", "I want to finish the course.")["suggestion"])
        self.store.set_auto_collect(True)
        suggestion = self.store.record_turn("User", "I want to finish the course.")["suggestion"]
        self.assertEqual(suggestion["status"], "suggested")
        self.assertEqual(self.store.retrieve("course"), [])

    def test_yesterday_filters_in_the_local_timezone(self):
        self.store.set_share_enabled(True)
        self.store.set_category_share("episode", True)
        now = datetime(2026, 12, 16, 15, 0, tzinfo=ZoneInfo("America/New_York"))
        notice = self.store.record_turn("User", "Jarvis, remember that the workshop moved.")
        memory_id = notice["command"]["memory"]["id"]
        yesterday = (now - timedelta(days=1)).astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.store.connection.execute("UPDATE memories SET created_at = ? WHERE id = ?", (yesterday, memory_id))
        self.store.connection.commit()
        self.store._invalidate()
        found = self.store.retrieve("what happened yesterday", now=now)
        self.assertEqual(found[0]["id"], memory_id)
        self.assertEqual(self.store.retrieve("what happened last month", now=now), [])

    def test_embeddings_can_blend_later_without_a_new_database(self):
        lexical = combine_score(1.0, 0.2, 0.0, None)
        blended = combine_score(1.0, 0.2, 0.0, 1.0)
        self.assertNotEqual(lexical, blended)
        tables = {row[0] for row in self.store.connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        self.assertIn("memory_embeddings", tables)

    def test_legacy_files_are_imported_and_left_in_place(self):
        legacy = Path(self.tmp.name) / "long_term_memory"
        write_memory_file(legacy, "workshop.txt", "Remember the workshop layout.")
        set_share_enabled(legacy, True)
        set_approval(legacy, "workshop.txt", True)
        imported = self.store.import_legacy(legacy)
        self.assertEqual(imported, 1)
        self.assertTrue((legacy / "workshop.txt").is_file())
        rows = self.store.search_local("workshop", status="active")
        self.assertEqual(rows[0]["share_approved"], 1)
        self.assertEqual(self.store.import_legacy(legacy), 0)

    def _approve_color(self, sentence):
        self.store.set_share_enabled(True)
        remembered = self.store.record_turn("User", sentence)
        memory_id = remembered["command"]["memory"]["id"]
        self.store.set_approval(memory_id, True)
        return memory_id

    def test_british_and_american_spelling_retrieve_the_same_fact(self):
        self._approve_color("Jarvis, remember that my favorite color is green.")
        for question in ("What is my favourite colour?", "favorite color?", "my favorite color?"):
            context = self.store.share_context(question)
            self.assertIn("My favorite color is green.", context)
            self.assertNotIn("blue", context.lower())

    def test_current_fact_wins_over_an_older_color_and_conversation(self):
        self._approve_color("Jarvis, remember that my favorite color is blue.")
        self.store.record_turn("User", "Earlier I said my favourite colour was blue.")
        self._approve_color("Jarvis, remember that my favourite colour is green.")
        active = self.store.search_local("color", status="active")
        self.assertEqual(len(active), 1)
        self.assertIn("green", active[0]["content"])
        context = self.store.share_context("What is my favourite colour?")
        self.assertIn("My favorite color is green.", context)
        self.assertNotIn("blue", context.lower())
        startup = self.store.startup_context()
        self.assertIn("green", startup.lower())
        self.assertNotIn("blue", startup.lower())

    def test_a_missing_memory_is_not_invented(self):
        self.assertEqual(self.store.share_context("What is my favourite colour?"), "")
        self.store.set_share_enabled(True)
        context = self.store.share_context("What is my favourite colour?")
        self.assertIn("do not remember", context.lower())
        self.assertIn("Do not guess or invent a memory.", context)
        self.assertNotIn("green", context.lower())
        self.assertNotIn("blue", context.lower())
        self.assertEqual(self.store.share_context("What time is it?"), "")

    def test_a_rambling_request_is_stored_as_a_clean_fact(self):
        self.store.set_auto_collect(True)
        notice = self.store.record_turn(
            "User",
            "I want to that you remember that my favorite color is green, okay?",
        )
        self.assertEqual(notice["suggestion"]["content"], "My favorite color is green.")
        self.assertEqual(notice["suggestion"]["subject"], "favorite color")

    def test_an_older_rambling_row_is_quoted_as_the_clean_fact(self):
        self.store.set_share_enabled(True)
        stamp = "2026-12-16T19:41:55Z"
        self.store.connection.execute(
            """
            INSERT INTO memories(
                kind, subject, content, status, created_at, updated_at,
                share_approved, content_hash, normalized
            ) VALUES ('preference', 'green, okay?', ?, 'active', ?, ?, 1, 'legacy-green', 'green')
            """,
            ("I want to that you remember that my favorite color is green, okay?", stamp, stamp),
        )
        self.store.connection.commit()
        self.store._invalidate()
        context = self.store.share_context("What is my favourite colour?")
        self.assertIn("My favorite color is green.", context)
        self.assertNotIn("okay", context.lower())

    def test_the_same_fact_is_retrieved_after_the_database_reopens(self):
        self._approve_color("Jarvis, remember that my favorite color is green.")
        path = self.store.path
        self.store.close()
        self.store = MemoryStore(path)
        context = self.store.share_context("What is my favourite colour?")
        self.assertIn("My favorite color is green.", context)
        self.assertIn("green", self.store.startup_context().lower())

    def test_one_question_returns_every_matching_fact(self):
        self._approve_color("Jarvis, remember that my favorite food is pizza.")
        self._approve_color("Jarvis, remember that my favorite color is green, not blue.")
        result = self.store.authoritative_recall("Remind me my favorite food and my favorite color.")
        self.assertIn("My favorite food is pizza.", result)
        self.assertIn("My favorite color is green, not blue.", result)

    def test_an_update_or_forget_is_visible_on_the_next_lookup(self):
        self._approve_color("Jarvis, remember that my favorite food is pizza.")
        self._approve_color("Jarvis, remember that my favorite color is green, not blue.")
        self.store.forget("pizza")
        forgotten = self.store.authoritative_recall("What is my favorite food and my favorite color?")
        self.assertNotIn("pizza", forgotten.lower())
        self.assertIn("My favorite color is green, not blue.", forgotten)
        self._approve_color("Jarvis, remember that my favorite food is pasta.")
        updated = self.store.authoritative_recall("Remind me my favorite food and my favorite color.")
        self.assertIn("My favorite food is pasta.", updated)
        self.assertNotIn("pizza", updated.lower())
        self.assertIn("My favorite color is green, not blue.", updated)

    def test_blender_and_lab_commands_do_not_retrieve_unrelated_preferences(self):
        self.store.set_share_enabled(True)
        self.store.set_category_share("preference", True)
        self._approve_color("Jarvis, remember that my favorite color is green, not blue.")
        self._approve_color("Jarvis, remember that my favorite TV show is Example Show.")
        colour_command = "Change TestCube's colour to red"
        show_command = "Show TestCube in the Engineering Lab"
        export_command = "Export this model"
        slice_command = "Slice StarkCube for the P2S"
        self.assertEqual(self.store.retrieve(colour_command), [])
        self.assertEqual(self.store.retrieve(show_command), [])
        self.assertEqual(self.store.retrieve(export_command), [])
        self.assertEqual(self.store.retrieve(slice_command), [])
        self.assertIn("not a personal memory question", self.store.authoritative_recall(colour_command))
        self.assertNotIn("favorite color", self.store.authoritative_recall(colour_command).lower())
        self.assertNotIn("example show", self.store.authoritative_recall(show_command).lower())
        recalled = self.store.authoritative_recall("What is my favourite colour?")
        self.assertIn("My favorite color is green, not blue.", recalled)
        show = self.store.authoritative_recall("What is my favorite TV show?")
        self.assertIn("Example Show", show)
        mixed = "Make a 10 mm cube and what is my favorite color?"
        self.assertEqual(self.store.retrieve(mixed), [])
        self.assertIn("not a personal memory question", self.store.authoritative_recall(mixed))
        self.assertNotIn("favorite color", self.store.authoritative_recall(mixed).lower())

    def test_a_coding_request_does_not_retrieve_a_preference_from_the_word_not(self):
        self.store.set_share_enabled(True)
        self.store.set_category_share("preference", True)
        self._approve_color("Jarvis, remember that my favorite color is green, not blue.")
        coding = "Write a Python program that calculates the area of a circle. Do not run it."
        self.assertEqual(self.store.retrieve(coding), [])
        recalled = self.store.authoritative_recall("What is my favourite colour?")
        self.assertIn("My favorite color is green, not blue.", recalled)
        negated = self.store.retrieve("is my favorite color not blue")
        self.assertEqual(negated[0]["subject"], "favorite color")

    def test_spoken_questions_refresh_memory_context_as_terms_arrive(self):
        self.assertIsNone(next_memory_context((), "What is"))
        short = next_memory_context((), "favorite color?")
        self.assertIn("color", short)
        partial = next_memory_context((), "What is my favourite")
        full = next_memory_context(partial, "What is my favourite colour?")
        self.assertIsNotNone(full)
        self.assertIn("color", full)
        self.assertIsNone(next_memory_context(full, "What is my favourite colour?"))


if __name__ == "__main__":
    unittest.main()
