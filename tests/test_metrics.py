"""Regression tests for recorded time and estimated API spend."""

import json
import unittest
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from ps_agent.agent import Run, save_json
from ps_agent.metrics import estimate_call, run_metrics
from ps_agent.models import ReplyTranslation
from ps_agent.web import sync_reply


def call(usage=None, **details):
    return {
        "model": "gpt-6-luna",
        "usage": usage or {"input_tokens": 1_000, "output_tokens": 400},
        "web_search_calls": 0,
        **details,
    }


def event(stage, seconds, model_calls=(), **details):
    return {
        "stage": stage,
        "started_at": "2026-12-09T12:00:00+00:00",
        "seconds": seconds,
        "model_calls": list(model_calls),
        **details,
    }


class RunMetricsTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)

    def write_trace(self, *events):
        with (self.path / "trace.jsonl").open("w", encoding="utf-8") as trace:
            for entry in events:
                trace.write(json.dumps(entry) + "\n")

    def test_usage_and_search_are_billed_once(self):
        usage = {
            "input_tokens": 12_000,
            "input_tokens_details": {
                "cached_tokens": 4_000,
                "cache_write_tokens": 7_000,
                "cache_write_tokens_details": {"ttl_30m_tokens": 3_000, "ttl_12h_tokens": 4_000},
            },
            "output_tokens": 2_000,
            "output_tokens_details": {"reasoning_tokens": 1_000},
        }
        self.assertEqual(estimate_call(call(usage, web_search_calls=2)), Decimal("0.022515"))

    def test_long_context_prices_apply_to_the_whole_call(self):
        usage = {"input_tokens": 300_000, "output_tokens": 2_000}
        self.assertEqual(estimate_call(call(usage)), Decimal("0.0615"))

    def test_actual_search_output_items_are_recorded(self):
        response = SimpleNamespace(
            id="response-example", model="gpt-6-luna", service_tier="default", status="completed",
            usage=SimpleNamespace(model_dump=lambda: {"input_tokens": 1000, "output_tokens": 400}),
            output=[
                SimpleNamespace(type="reasoning"),
                SimpleNamespace(type="web_search_call"),
                SimpleNamespace(type="web_search_call"),
                SimpleNamespace(type="message"),
            ],
        )
        with patch("ps_agent.agent.OpenAI"):
            run = Run(self.path)
        run.record(response)
        self.assertEqual(run.calls[0]["web_search_calls"], 2)
        self.assertEqual(estimate_call(run.calls[0]), Decimal("0.0203"))

    def test_elapsed_time_uses_generation_wall_time_and_includes_failed_sync(self):
        self.write_trace(
            event("draft", 8, [call()]),
            event("generation", 12),
            event("reply-sync", 2, [call()], status="failed"),
            event("reply-sync", 1, [], revision=1),
            event("incoming-translation-retry", 3, [call()]),
        )
        self.assertEqual(run_metrics(self.path), {
            "elapsed_seconds": 18,
            "estimated_cost_usd": 0.0009,
            "partial_cost": False,
        })

    def test_legacy_search_and_unreported_usage_mark_cost_as_partial(self):
        legacy_call = call()
        del legacy_call["web_search_calls"]
        self.write_trace(
            event("research-plan", 2, [call()]),
            event("referral-search", 4, [legacy_call],
                  started_at="2026-12-09T12:00:03+00:00"),
        )
        with (self.path / "trace.jsonl").open("a", encoding="utf-8") as trace:
            trace.write('{"stage":')
        self.assertEqual(run_metrics(self.path), {
            "elapsed_seconds": 7,
            "estimated_cost_usd": 0.0006,
            "partial_cost": True,
        })

    def test_active_generation_has_time_before_model_usage_arrives(self):
        with patch("ps_agent.metrics.monotonic", return_value=105):
            self.assertEqual(run_metrics(self.path, started=100), {
                "elapsed_seconds": 5,
                "estimated_cost_usd": None,
                "partial_cost": False,
            })

    def test_paid_sync_appends_usage_without_rewriting_generation(self):
        self.write_trace(event("generation", 12))
        for filename in ("final_email.txt", "final_email_en.txt"):
            (self.path / filename).write_text("Previous reply.\n", encoding="utf-8")
        save_json(self.path / "final_answer.json", {"reply_language": "French"})

        with patch("ps_agent.web.Run") as model:
            client = model.return_value
            client.calls = []

            def translate(*args, **kwargs):
                client.calls.append(call())
                return ReplyTranslation(text="Translated reply.\n")

            client.structured.side_effect = translate
            sync_reply(self.path, "english", "Edited reply.\n", 0)

        self.assertEqual(run_metrics(self.path)["estimated_cost_usd"], 0.0003)
        events = [json.loads(line) for line in (self.path / "trace.jsonl").read_text().splitlines()]
        self.assertEqual(events[0]["stage"], "generation")
        self.assertEqual(events[1]["stage"], "reply-sync")
        self.assertEqual(events[1]["revision"], 1)
