"""Chat previews stay scoped, cheap, and independent of chat readiness."""
import unittest
from pathlib import Path
from unittest.mock import patch

import context_chat_library as library


class PreviewTests(unittest.TestCase):
    def preview(self, entries, rows, **kwargs):
        with patch.object(library.ctl, "selected_context", return_value={"id": "owner"}) as selected, \
                patch.object(library, "read_index", return_value=({"chats": entries}, None, None, None)), \
                patch.object(library, "database_path", return_value=Path("/unused")), \
                patch.object(library, "native_rows", return_value=rows) as native, \
                patch.object(library, "observe_conversation", side_effect=AssertionError("Preview must not update readiness")):
            value = library.preview_summaries("owner", **kwargs)
        selected.assert_called_once_with("owner")
        native.assert_called_once_with(Path("/unused"), owner="owner")
        return value

    def row(self, chat, updated, title, parent=None):
        return {"chat": chat, "updated": updated, "title": title, "parent": parent}

    def test_live_titles_win_and_roots_deduplicate_against_portable_chats(self):
        value = self.preview(
            {"same": {"title": "Old title", "updated": 1},
             "portable": {"title": "Other machine", "updated": 2}},
            {"local": self.row("same", 3, "Fresh title"),
             "child": self.row("same", 4, "Investigator", parent="local")})
        self.assertEqual(value["context_id"], "owner")
        self.assertEqual([item["title"] for item in value["chats"]], ["Fresh title", "Other machine"])
        self.assertEqual(value["total"], 2)

    def test_portable_newer_title_wins_and_deleted_chats_stay_hidden(self):
        value = self.preview(
            {"same": {"title": "New title", "updated": 9},
             "deleted": {"deleted": True, "updated": 10}},
            {"local": self.row("same", 3, "Old local"),
             "deleted": self.row("deleted", 20, "Still deleted")})
        self.assertEqual([item["title"] for item in value["chats"]], ["New title"])

    def test_limit_preserves_total_and_newest_order(self):
        value = self.preview({}, {str(i): self.row(str(i), i, str(i)) for i in range(20)})
        self.assertEqual(len(value["chats"]), 12)
        self.assertEqual(value["chats"][0]["updated"], 19)
        self.assertEqual(value["total"], 20)

    def test_missing_archive_still_shows_local_chats(self):
        with patch.object(library.ctl, "selected_context", return_value={"id": "owner"}), \
                patch.object(library, "read_index", side_effect=OSError("Archive offline")), \
                patch.object(library, "database_path", return_value=Path("/unused")), \
                patch.object(library, "native_rows", return_value={"local": self.row("local", 1, "Local")}):
            value = library.preview_summaries("owner")
        self.assertEqual(value["chats"][0]["title"], "Local")
        self.assertEqual(value["errors"], ["Archive offline"])

    def test_missing_database_still_shows_portable_chats(self):
        with patch.object(library.ctl, "selected_context", return_value={"id": "owner"}), \
                patch.object(library, "read_index", return_value=({"chats": {"chat": {"title": "Portable", "updated": 1}}}, None, None, None)), \
                patch.object(library, "database_path", side_effect=RuntimeError("Database unavailable")):
            value = library.preview_summaries("owner")
        self.assertEqual(value["chats"][0]["title"], "Portable")
        self.assertTrue(value["errors"])

    def test_unknown_context_rejected_without_reading_chats(self):
        with patch.object(library.ctl, "selected_context", return_value=None), \
                patch.object(library, "native_rows", side_effect=AssertionError("No database reads")):
            with self.assertRaisesRegex(ValueError, "owner is unavailable"):
                library.preview_summaries("missing")


if __name__ == "__main__":
    unittest.main()
