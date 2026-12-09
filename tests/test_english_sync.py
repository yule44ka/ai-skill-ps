"""Verify that English edits are copied unchanged without a translation request."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from ps_agent.agent import save_json
from ps_agent.models import is_english_language
from ps_agent.web import sync_reply


class EnglishSyncTest(unittest.TestCase):
    def test_english_language_labels_exclude_mixed_labels(self):
        for language in ("English", "en_US", "en-GB", "British English", "English (US)"):
            with self.subTest(language=language):
                self.assertTrue(is_english_language(language))
        for language in ("French", "Mixed", "English and French", "English (mixed)"):
            with self.subTest(language=language):
                self.assertFalse(is_english_language(language))

    def test_sync_copies_the_english_text_without_creating_a_model_client(self):
        with TemporaryDirectory() as working:
            path = Path(working)
            for name in ("final_email.txt", "final_email_en.txt"):
                (path / name).write_text("Original reply.\n", encoding="utf-8")
            save_json(path / "final_answer.json", {"reply_language": "en-US"})
            with patch("ps_agent.web.Run") as model:
                text = "Subject: Re: TeamCity\n\nWe can discuss your request on Tuesday.\n"
                synced = sync_reply(path, "english", text, 0)
                model.assert_not_called()
            self.assertEqual(synced["copies"], {"original": text, "english": text})
            self.assertEqual(synced["revision"], 1)
