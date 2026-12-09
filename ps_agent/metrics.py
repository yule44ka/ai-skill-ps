"""Measure run time and estimate API spend from the recorded Responses usage."""

import json
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from time import monotonic

# GPT-6 Luna global Standard USD rates as of December 9, 2026.
# https://developers.openai.com/api/docs/models/gpt-6-luna
# https://developers.openai.com/api/docs/pricing#tools
INPUT_PER_MILLION = Decimal("0.10")
OUTPUT_PER_MILLION = Decimal("0.50")
WEB_SEARCH_PER_CALL = Decimal("0.01")
LONG_CONTEXT_TOKENS = 272_000
SEARCH_STAGES = {"company-research", "referral-search", "web-recheck"}
FOLLOW_UP_STAGES = {"reply-sync", "incoming-translation-retry"}
TIER_MULTIPLIERS = {
    None: Decimal(1), "auto": Decimal(1), "default": Decimal(1), "standard": Decimal(1),
    "flex": Decimal("0.5"), "fast": Decimal(2), "priority": Decimal(2),
}


@contextmanager
def trace_event(path: Path, stage: str, *, started: float | None = None):
    now = monotonic()
    started = now if started is None else started
    wall_start = datetime.now(timezone.utc) - timedelta(seconds=now - started)
    event = {"stage": stage, "started_at": wall_start.isoformat(), "model_calls": []}
    try:
        yield event
    except Exception as error:
        event.update(status="failed", error_type=type(error).__name__)
        raise
    else:
        event["status"] = "completed"
    finally:
        event["seconds"] = round(monotonic() - started, 3)
        with (path / "trace.jsonl").open("a", encoding="utf-8") as trace:
            trace.write(json.dumps(event) + "\n")


def estimate_call(call: dict) -> Decimal | None:
    model = call.get("model", "")
    usage = call.get("usage")
    tier = TIER_MULTIPLIERS.get(call.get("service_tier"))
    if not usage or tier is None or not (model == "gpt-6-luna" or model.startswith("gpt-6-luna-")):
        return None

    input_tokens = usage.get("input_tokens")
    output_tokens = usage.get("output_tokens")
    if not isinstance(input_tokens, int) or not isinstance(output_tokens, int):
        return None
    details = usage.get("input_tokens_details") or {}
    cache_reads = details.get("cached_tokens") or 0
    cache_writes = details.get("cache_write_tokens") or 0
    write_details = details.get("cache_write_tokens_details") or {}
    long_writes = write_details.get("ttl_12h_tokens") or 0
    ordinary = input_tokens - cache_reads - cache_writes
    short_writes = cache_writes - long_writes
    if min(ordinary, short_writes) < 0:
        return None

    input_cost = INPUT_PER_MILLION * (
        ordinary + cache_reads * Decimal("0.1") + short_writes * Decimal("1.25")
        + long_writes * Decimal("2.5")
    )
    output_cost = OUTPUT_PER_MILLION * output_tokens
    if input_tokens > LONG_CONTEXT_TOKENS:
        input_cost *= 2
        output_cost *= Decimal("1.5")
    return (input_cost + output_cost) * tier / 1_000_000 + (
        WEB_SEARCH_PER_CALL * call.get("web_search_calls", 0)
    )


def run_metrics(path: Path, *, started: float | None = None) -> dict:
    try:
        with (path / "trace.jsonl").open(encoding="utf-8") as trace:
            events = [json.loads(line) for line in trace if line.endswith("\n")]
    except (OSError, ValueError):
        events = []

    generation = next((event["seconds"] for event in events if event["stage"] == "generation"), None)
    if generation is None and started is not None:
        generation = monotonic() - started
    if generation is None:
        stages = [event for event in events if event["stage"] not in FOLLOW_UP_STAGES]
        if stages:
            first = datetime.fromisoformat(stages[0]["started_at"])
            last = datetime.fromisoformat(stages[-1]["started_at"])
            generation = max(0, (last - first).total_seconds()) + stages[-1]["seconds"]
    sync_events = [event for event in events if event["stage"] == "reply-sync"]
    follow_up_time = sum(event["seconds"] for event in events if event["stage"] in FOLLOW_UP_STAGES)

    costs = []
    partial = (path / "synced_reply.json").exists() and not any(event.get("revision") == 1 for event in sync_events)
    for event in events:
        for call in event["model_calls"]:
            cost = estimate_call(call)
            if cost is not None:
                costs.append(cost)
            if cost is None or (event["stage"] in SEARCH_STAGES and "web_search_calls" not in call):
                partial = True

    return {
        "elapsed_seconds": round((generation or 0) + follow_up_time, 3)
        if generation is not None or follow_up_time else None,
        "estimated_cost_usd": float(sum(costs)) if costs else None,
        "partial_cost": partial,
    }
