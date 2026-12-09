"""Regression tests for translation and independent evidence alignment."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from ps_agent.agent import ModelOutputError, align_initial_email
from ps_agent.models import EmailTranslation, TranslatedQuote


class IncomingTranslationTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)

    def test_completed_translation_survives_missing_or_invalid_quote_alignment(self):
        original = "Our support team needs help with TeamCity today."
        english = "Our support team needs assistance with TeamCity this morning."
        run = Mock(path=self.path)
        run.structured.return_value = EmailTranslation(
            english_text=english,
            quotes=[
                TranslatedQuote(id="quote_1", quote="support team"),
                TranslatedQuote(id="quote_2", quote="help"),
                TranslatedQuote(id="quote_3", quote="this morning"),
                TranslatedQuote(id="quote_3", quote="morning"),
                TranslatedQuote(id="unknown", quote="assistance"),
            ],
        )
        result = align_initial_email(run, original, "Mixed", ["support team", "help", "today", "TeamCity"])
        self.assertEqual(result["translation_status"], "translated")
        self.assertEqual(result["unaligned_quote_count"], 3)
        self.assertEqual((self.path / result["english_file"]).read_text(encoding="utf-8"), english)
        self.assertEqual(result["quotes"][0]["english"]["quote"], "support team")
        self.assertTrue(all(quote["english"] is None for quote in result["quotes"][1:]))
        self.assertEqual([quote["original"]["quote"] for quote in result["quotes"]],
                         ["support team", "help", "today", "TeamCity"])
        run.structured.assert_called_once()

    def test_empty_translation_retries_and_can_fall_back_to_original(self):
        run = Mock(path=self.path)
        run.structured.return_value = EmailTranslation(english_text=" ", quotes=[])
        with self.assertRaises(ModelOutputError):
            align_initial_email(run, "The builds fail.", "Mixed", ["builds"])
        self.assertEqual(run.structured.call_count, 2)
        result = align_initial_email(run, "The builds fail.", "Mixed", ["builds"], translate=False)
        self.assertEqual(result["translation_status"], "unavailable")
        self.assertIsNone(result["english_file"])
        self.assertEqual(result["quotes"][0]["original"]["quote"], "builds")
