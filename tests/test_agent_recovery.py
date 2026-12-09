"""Regression tests for draft validation and partial run results."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from openai import OpenAIError
from pydantic import ValidationError

from ps_agent.agent import DraftValidationError, ModelOutputError, Run, run_agent
from ps_agent.knowledge import SNAPSHOT
from ps_agent.models import (
    Assessment, Draft, EmailTranslation, Insight, LocalizedDraft, ResearchPlan, Review, Statement,
    assessment_schema, quote_location,
)

EMAIL = "Our existing TeamCity builds fail after an upgrade."
TEMPLATE_URL = "https://www.jetbrains.com/teamcity/support/"
UNLISTED_URL = "https://example.com/unlisted-support"
TEAMCITY_SERVICE = "TeamCity Deployment and Migration"
PLUGIN_SERVICE = "Custom Plugin Development"


def support_reply(url: str) -> Draft:
    return Draft(greeting="Hi,", statements=[
        Statement(
            statement=f"Please contact TeamCity Support at {url}",
            email_quotes=[EMAIL],
            rationale="Support referral.",
            source_urls=[url],
        )
    ])


FIRST_DRAFT = Draft(greeting="Hi,", statements=[
    Statement(
        statement="Thanks for contacting us about your TeamCity builds.",
        email_quotes=[EMAIL],
        rationale="Acknowledgement.",
        source_urls=[],
    )
])
REVIEWED = Review(weak_points=[], knowledge_queries=[], official_web_topic=None)
REVISE = Review(
    weak_points=["Provide a verified support channel."],
    knowledge_queries=[],
    official_web_topic=None,
)


class FixtureRun(Run):
    def __init__(
        self, path, *, first_draft=FIRST_DRAFT, review=REVIEWED, revised_draft=None,
        revision_review=REVIEWED, translation_error=False, search_error=False,
        message_language="English", reply_language="English", request_class="Technical Support",
        service_matches=(), assessment_insights=None, fact_error=False,
    ):
        self.path = path
        self.stage_number = 0
        self.first_draft = first_draft
        self.review = review
        self.revised_draft = revised_draft
        self.revision_review = revision_review
        self.translation_error = translation_error
        self.search_error = search_error
        self.message_language = message_language
        self.reply_language = reply_language
        self.request_class = request_class
        self.service_matches = service_matches
        self.assessment_insights = assessment_insights
        self.fact_error = fact_error
        self.classification_attempts = 0
        self.translation_attempts = 0
        self.attempted_repairs = 0

    def structured(self, output, instruction, data, *, max_output_tokens=5500):
        if output is ResearchPlan:
            return ResearchPlan(
                company=None, message_language="Mixed" if self.translation_error else self.message_language,
                reply_language=self.reply_language, public_referral_topic="TeamCity support",
                knowledge_queries=["TeamCity"],
            )
        if issubclass(output, Assessment):
            self.classification_attempts += 1
            insights = self.assessment_insights
            if insights is None:
                insights = [Insight(
                    quote=EMAIL, rationale="An existing setup needs support.",
                    source_urls=[], potential_answers=["Refer to support."],
                )]
            return output(
                request_class=self.request_class, ps_services=list(self.service_matches),
                rationale="Request assessment.", source_urls=[], insights=insights,
            )
        if output is Draft:
            result = self.revised_draft if "review_feedback" in data else self.first_draft
            if "validation_feedback" in data:
                self.attempted_repairs += 1
        elif output is Review:
            result = self.revision_review if "review_feedback" in data else self.review
        elif output is EmailTranslation:
            self.translation_attempts += 1
            result = ModelOutputError("Translation did not complete.")
        else:
            raise AssertionError(output)
        if isinstance(result, Exception):
            raise result
        return result

    def web_search(self, topic, *, official=False):
        if official and self.search_error:
            raise OpenAIError("Referral search unavailable.")
        return {"summary": "", "sources": []}

    def extract_facts(self, validator, *, email="", company=None):
        if self.fact_error:
            raise ModelOutputError("Facts did not pass evidence validation.")
        return {"facts": []}, {}


class DraftRecoveryTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        mock = patch("ps_agent.agent.KnowledgeBase")
        self.addCleanup(mock.stop)
        kb = mock.start().return_value
        kb.services = [
            path.read_text(encoding="utf-8").splitlines()[0].removeprefix("# ")
            for path in SNAPSHOT.glob("services/*/README.md")
        ]
        kb.document_count = 0
        kb.node_count = 0
        kb.index_status = "loaded"
        kb.search.return_value = {"results": {}}

    def run_fixture(self, **options):
        run_agent(FixtureRun(self.path, **options), EMAIL, "Re: TeamCity", None)
        return json.loads((self.path / "final_answer.json").read_text(encoding="utf-8"))

    def test_initial_review_failure_keeps_first_draft(self):
        evidence = self.run_fixture(review=OpenAIError("Review unavailable."))
        self.assertEqual(evidence["review_status"], "needs_human_review")
        self.assertEqual(evidence["statements"][0]["statement"], FIRST_DRAFT.statements[0].statement)

    def test_template_url_can_support_a_revised_reply(self):
        evidence = self.run_fixture(review=REVISE, revised_draft=support_reply(TEMPLATE_URL))
        self.assertEqual(evidence["review_status"], "reviewed")
        self.assertEqual(evidence["statements"][0]["sources"][0]["url"], TEMPLATE_URL)

    def test_draft_only_keeps_evidence_and_rejects_a_link_in_the_localized_revision(self):
        first_draft = FIRST_DRAFT.model_copy(update={
            "statements": [FIRST_DRAFT.statements[0].model_copy(update={
                "statement": "Please contact TeamCity Support.",
                "source_urls": [TEMPLATE_URL],
            })],
            "localized": LocalizedDraft(
                subject=None, greeting="Bonjour,",
                statements=["Veuillez contacter l’assistance TeamCity."], closing="Cordialement,",
            ),
        })
        revised = first_draft.model_copy(update={
            "localized": first_draft.localized.model_copy(update={
                "statements": ["Veuillez consulter [l’assistance TeamCity](/support)."],
            }),
        })
        run = FixtureRun(
            self.path, first_draft=first_draft, review=REVISE, revised_draft=revised,
            message_language="French", reply_language="French",
        )
        run.draft_only = True
        run_agent(run, EMAIL, f"Re: TeamCity {TEMPLATE_URL}", None)

        original = (self.path / "final_email.txt").read_text(encoding="utf-8")
        english = (self.path / "final_email_en.txt").read_text(encoding="utf-8")
        self.assertIn("Subject: Re: TeamCity\n", original)
        self.assertNotIn(TEMPLATE_URL, english)
        self.assertIn("Veuillez contacter l’assistance TeamCity.", original)
        self.assertIn("Please contact TeamCity Support.", english)
        self.assertEqual(run.attempted_repairs, 1)
        evidence = json.loads((self.path / "final_answer.json").read_text(encoding="utf-8"))
        self.assertEqual(evidence["statements"][0]["sources"][0]["url"], TEMPLATE_URL)

    def test_rejected_revision_retains_first_draft_and_review(self):
        evidence = self.run_fixture(review=REVISE, revised_draft=support_reply(UNLISTED_URL))
        self.assertEqual(evidence["review_status"], "needs_human_review")
        self.assertIn(REVISE.weak_points[0], evidence["remaining_weak_points"])
        self.assertNotIn(UNLISTED_URL, evidence["statements"][0]["statement"])

    def test_revision_api_failure_retains_first_draft(self):
        evidence = self.run_fixture(review=REVISE, revised_draft=OpenAIError("Revision unavailable."))
        self.assertEqual(evidence["review_status"], "needs_human_review")
        self.assertEqual(evidence["statements"][0]["statement"], FIRST_DRAFT.statements[0].statement)

    def test_failed_second_review_keeps_validated_revision(self):
        evidence = self.run_fixture(
            review=REVISE, revised_draft=support_reply(TEMPLATE_URL),
            revision_review=ModelOutputError("Review did not complete."),
        )
        self.assertEqual(evidence["review_status"], "needs_human_review")
        self.assertIn(TEMPLATE_URL, evidence["statements"][0]["statement"])

    def test_second_revision_uses_latest_review_feedback(self):
        unsupported = Draft(greeting="Hi,", statements=[
            Statement(
                statement="We will send a quote and payment instructions after scoping.",
                email_quotes=[EMAIL],
                rationale="Respond to the commercial inquiry.",
                source_urls=[],
            )
        ])
        commercial_review = REVISE.model_copy(update={
            "weak_points": ["Remove the unsupported promise about quote and payment timing."],
        })
        revisions = iter((unsupported, support_reply(TEMPLATE_URL)))
        reviews = iter((REVISE, commercial_review, REVIEWED))
        run = FixtureRun(self.path)
        structured = run.structured

        def respond(output, instruction, data, **kwargs):
            if output is Draft and "review_feedback" in data:
                revised = next(revisions)
                if revised is not unsupported:
                    self.assertEqual(data["review_feedback"], commercial_review.weak_points)
                    self.assertEqual(data["previous_draft"], unsupported.model_dump())
                return revised
            if output is Review:
                return next(reviews)
            return structured(output, instruction, data, **kwargs)

        with patch.object(run, "structured", side_effect=respond):
            run_agent(run, EMAIL, "Re: TeamCity", None)

        evidence = json.loads((self.path / "final_answer.json").read_text(encoding="utf-8"))
        self.assertEqual(evidence["review_status"], "reviewed")
        self.assertEqual(evidence["remaining_weak_points"], [])
        self.assertEqual(evidence["statements"][0]["statement"], support_reply(TEMPLATE_URL).statements[0].statement)

    def test_translation_failure_keeps_original_evidence_and_both_replies(self):
        evidence = self.run_fixture(translation_error=True)
        quote = evidence["statements"][0]["email_evidence"][0]
        self.assertEqual(quote["quote"], EMAIL)
        self.assertIsNone(quote["english"])
        self.assertFalse((self.path / "initial_email_en.txt").exists())
        self.assertTrue((self.path / "final_email.txt").exists())
        self.assertTrue((self.path / "final_email_en.txt").exists())

    def test_referral_search_failure_keeps_template_sources(self):
        evidence = self.run_fixture(search_error=True, first_draft=support_reply(TEMPLATE_URL))
        self.assertIn(TEMPLATE_URL, evidence["statements"][0]["statement"])
        self.assertIn("The official referral search was unavailable.", evidence["notices"])

    def test_assessment_schema_rejects_labels_outside_the_guide(self):
        schema = assessment_schema(["PS / Deployment"], [TEAMCITY_SERVICE, PLUGIN_SERVICE])
        properties = schema.model_json_schema()["properties"]
        self.assertEqual(properties["ps_services"]["items"]["enum"], [TEAMCITY_SERVICE, PLUGIN_SERVICE])
        with self.assertRaises(ValidationError) as caught:
            schema(request_class="Deployment", ps_services=["TeamCity Deployment & Migration"],
                   rationale="Migration.", source_urls=[], insights=[
                       Insight(quote=EMAIL, rationale="The sender needs assistance.",
                               source_urls=[], potential_answers=["Ask about scope."])
                   ])
        self.assertEqual({issue["loc"][0] for issue in caught.exception.errors()}, {"request_class", "ps_services"})

    def test_service_matches_are_sorted_and_deduplicated_without_a_retry(self):
        run = FixtureRun(
            self.path, request_class="PS / Deployment",
            service_matches=(TEAMCITY_SERVICE, PLUGIN_SERVICE, TEAMCITY_SERVICE),
        )
        run_agent(run, EMAIL, "Re: TeamCity", None)
        self.assertEqual(run.classification_attempts, 1)
        classified = json.loads(next(self.path.glob("*-classification.json")).read_text(encoding="utf-8"))
        self.assertEqual(classified["ps_services"], [PLUGIN_SERVICE, TEAMCITY_SERVICE])
        self.assertEqual(classified["ps_service"], f"{PLUGIN_SERVICE} | {TEAMCITY_SERVICE}")

    def test_non_ps_request_keeps_no_service_matches(self):
        evidence = self.run_fixture(service_matches=(TEAMCITY_SERVICE,))
        self.assertEqual(evidence["classification"]["request_class"], "Technical Support")
        self.assertEqual(evidence["classification"]["ps_services"], [])
        self.assertEqual(evidence["classification"]["ps_service"], "NaN")

    def test_non_verbatim_and_unsourced_insights_do_not_block_classification(self):
        insights = [
            Insight(quote="troubleshooting the builds", rationale="Paraphrased request.",
                    source_urls=[], potential_answers=["Refer to support."]),
            Insight(quote="after an upgrade", rationale="An uncited source.",
                    source_urls=[UNLISTED_URL], potential_answers=["Refer to support."]),
            Insight(quote="TeamCity", rationale="This is the product in use.",
                    source_urls=[], potential_answers=["Refer to support."]),
        ]
        evidence = self.run_fixture(assessment_insights=insights)
        analysis = json.loads(next(self.path.glob("*-email-analysis.json")).read_text(encoding="utf-8"))
        self.assertEqual(analysis["discarded_insights"], 2)
        self.assertEqual(evidence["classification"]["request_class"], "Technical Support")
        self.assertEqual([item["original"]["quote"] for item in evidence["incoming_highlights"]], ["TeamCity"])

    def test_unavailable_fact_extraction_keeps_classification_and_reply(self):
        evidence = self.run_fixture(fact_error=True)
        self.assertEqual(evidence["classification"]["request_class"], "Technical Support")
        self.assertIn("Structured email facts were unavailable. The reply used the original email.",
                      evidence["notices"])
        self.assertTrue((self.path / "final_email.txt").is_file())

    def test_draft_evidence_preserves_the_original_line_break(self):
        email = "Hello,\nOur existing TeamCity builds\nfail after an upgrade."
        run = FixtureRun(self.path, first_draft=FIRST_DRAFT.model_copy(deep=True))
        run_agent(run, email, "Re: TeamCity", None)
        evidence = json.loads((self.path / "final_answer.json").read_text(encoding="utf-8"))
        quote = evidence["statements"][0]["email_evidence"][0]
        self.assertEqual(quote["quote"], "Our existing TeamCity builds\nfail after an upgrade.")
        self.assertEqual(quote["quote"], email[quote["start_offset"]:quote["end_offset"]])
        self.assertEqual(run.attempted_repairs, 0)

    def test_mismatched_or_ambiguous_evidence_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "missing from the source text"):
            quote_location("builds pass", "builds\nfail")
        with self.assertRaisesRegex(ValueError, "multiple locations"):
            quote_location("builds fail", "builds\nfail, builds\t fail")

    def test_english_message_skips_translation_and_uses_one_reply(self):
        run = FixtureRun(self.path, message_language="en_GB", reply_language="French")
        run_agent(run, EMAIL, "Re: TeamCity", None)
        evidence = json.loads((self.path / "final_answer.json").read_text(encoding="utf-8"))
        self.assertEqual(evidence["reply_language"], "English")
        self.assertEqual(evidence["reply_translation_status"], "not_needed")
        self.assertEqual((self.path / "initial_email_en.txt").read_bytes(), EMAIL.encode("utf-8"))
        self.assertEqual((self.path / "final_email_en.txt").read_bytes(), (self.path / "final_email.txt").read_bytes())
        self.assertEqual(run.translation_attempts, 0)

    def test_never_publishes_an_invalid_first_draft(self):
        run = FixtureRun(self.path, first_draft=support_reply(UNLISTED_URL))
        with self.assertRaises(DraftValidationError):
            run_agent(run, EMAIL, "Re: TeamCity", None)
        self.assertEqual(run.attempted_repairs, 1)
        self.assertFalse((self.path / "final_answer.json").exists())
        self.assertEqual((self.path / "initial_email.txt").read_text(encoding="utf-8"), EMAIL)


if __name__ == "__main__":
    unittest.main()
