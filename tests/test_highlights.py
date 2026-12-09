"""Tests for selecting evidence highlights without overlapping the email text."""

import unittest

from ps_agent.highlights import excerpt_span, incoming_highlights, reply_highlights
from ps_agent.models import Draft, Insight, LocalizedDraft, Statement

COMPANY_URL = "https://example.com/company"
COMPANY_SOURCE = {"url": COMPANY_URL, "title": "Northstar Tools", "kind": "company_web"}


def insight(quote, rationale, urls=()):
    return Insight(quote=quote, rationale=rationale, source_urls=list(urls), potential_answers=["Reply."])


def quote_pairs(*pairs):
    return {
        original: {
            "id": f"quote_{index}",
            "original": {"quote": original},
            "english": {"quote": english},
        }
        for index, (original, english) in enumerate(pairs, start=1)
    }


class HighlightsTest(unittest.TestCase):
    def test_prefers_an_exact_term_over_a_substring_in_a_longer_word(self):
        text = "TEAM TRAINING about AI"
        span = excerpt_span(text, "AI")
        self.assertEqual(span["start_offset"], text.rindex("AI"))

    def test_company_wins_overlap_and_keeps_its_sources(self):
        text = "🛠️ Northstar Tools needs TeamCity migration help. Can we discuss next steps?"
        quotes = quote_pairs(
            ("Northstar Tools needs", "Northstar Tools needs"),
            ("Northstar Tools", "Northstar Tools"),
            ("TeamCity migration", "TeamCity migration"),
            ("Can we discuss next steps?", "Can we discuss next steps?"),
        )
        highlights = incoming_highlights(
            [
                insight("Northstar Tools needs", "The sender has a request."),
                insight("Northstar Tools", "The company makes workshop equipment.", [COMPANY_URL]),
                insight("TeamCity migration", "Migration is the goal."),
                insight("Can we discuss next steps?", "The sender wants a conversation."),
            ],
            quotes, text, text, {COMPANY_URL: COMPANY_SOURCE},
        )
        self.assertEqual([item["id"] for item in highlights], ["quote_2", "quote_3"])
        company = highlights[0]
        self.assertEqual(company["sources"], [COMPANY_SOURCE])
        self.assertEqual(company["rationale"], "The company makes workshop equipment.")
        span = company["original"]
        self.assertEqual(text[span["start_offset"]:span["end_offset"]], "Northstar Tools")

    def test_conflict_in_english_also_excludes_the_second_highlight(self):
        original = "Our setup needs a review. Please help clarify the deployment plan."
        english = "Please advise on the setup and deployment plan before we move ahead."
        quotes = quote_pairs(("setup", "setup and deployment"), ("deployment plan", "deployment plan"))
        highlights = incoming_highlights(
            [insight("setup", "Current environment."), insight("deployment plan", "Requested plan.")],
            quotes, original, english, {},
        )
        self.assertEqual([item["id"] for item in highlights], ["quote_1"])

    def test_original_highlight_is_available_without_english_translation(self):
        original = "Northstar Tools needs help migrating TeamCity to its new environment."
        highlights = incoming_highlights(
            [insight("Northstar Tools", "The sender names their company.", [COMPANY_URL])],
            quote_pairs(("Northstar Tools", "Northstar Tools")), original, None,
            {COMPANY_URL: COMPANY_SOURCE},
        )
        self.assertEqual(highlights[0]["original"]["quote"], "Northstar Tools")
        self.assertIsNone(highlights[0]["english"])

    def test_missing_english_excerpt_keeps_its_original_highlight(self):
        original = "Northstar Tools needs help migrating TeamCity to its new environment."
        english = "Northstar Tools requests help planning a TeamCity migration."
        pairs = quote_pairs(("Northstar Tools", "Northstar Tools"), ("TeamCity", "TeamCity"))
        pairs["Northstar Tools"]["english"] = None
        highlights = incoming_highlights(
            [insight("Northstar Tools", "The organization."), insight("TeamCity", "The requested product.")],
            pairs, original, english, {},
        )
        self.assertEqual([item["original"]["quote"] for item in highlights], ["Northstar Tools", "TeamCity"])
        self.assertIsNone(highlights[0]["english"])
        self.assertEqual(highlights[1]["english"]["quote"], "TeamCity")

    def test_reply_highlight_is_a_short_phrase_inside_both_statements(self):
        original_statement = "For TeamCity, a consultation is a good starting point."
        english_statement = "A TeamCity consultation could help plan the migration."
        draft = Draft(
            greeting="Hi,", localized=LocalizedDraft(
                subject=None, greeting="Hi,", closing="Best,",
                statements=[original_statement, "Send us some times."],
                highlights=["consultation", "Send us some times."],
            ),
            statements=[
                Statement(
                    statement=english_statement, highlight="TeamCity consultation",
                    rationale="The request involves migration planning.", email_quotes=[], source_urls=[],
                ),
                Statement(
                    statement="Send us some times.", highlight="Send us some times.",
                    rationale="A meeting could help.", email_quotes=[], source_urls=[],
                ),
            ],
        )
        marked = reply_highlights(draft, original_statement, english_statement)
        self.assertEqual(list(marked), [0])
        self.assertEqual(marked[0]["english"]["quote"], "TeamCity consultation")
        self.assertEqual(marked[0]["original"]["quote"], "consultation")

    def test_wrong_localized_excerpt_is_discarded_in_both_languages(self):
        original_statement = "A consultation could help."
        english_statement = "A TeamCity consultation could help plan the migration."
        draft = Draft(
            greeting="Hi,", localized=LocalizedDraft(
                subject=None, greeting="Hi,", closing="Best,",
                statements=[original_statement], highlights=["a new product"],
            ),
            statements=[
                Statement(
                    statement=english_statement, highlight="TeamCity consultation",
                    rationale="The request involves migration planning.", email_quotes=[], source_urls=[],
                )
            ],
        )
        self.assertEqual(reply_highlights(draft, original_statement, english_statement), {})
