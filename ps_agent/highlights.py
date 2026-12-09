"""Select short, non-overlapping evidence spans in both language copies."""

import re

from .models import Draft, Insight

MAX_EXCERPT_LENGTH = 72
MAX_WORDS = 9
MAX_COVERAGE = 0.45


def excerpt_span(text: str, excerpt: str | None) -> dict | None:
    if (
        not excerpt or excerpt != excerpt.strip() or len(excerpt) > MAX_EXCERPT_LENGTH
        or len(excerpt.split()) > MAX_WORDS or len(excerpt.splitlines()) != 1
    ):
        return None
    # Prefer a complete term if it also appears inside a longer word. Some languages
    # do not put spaces around phrases, so an exact substring still works there.
    whole_term = re.search(r"(?<!\w)" + re.escape(excerpt) + r"(?!\w)", text)
    start = whole_term.start() if whole_term else text.find(excerpt)
    if start < 0:
        return None
    return {"quote": excerpt, "start_offset": start, "end_offset": start + len(excerpt)}


def source_details(urls: list[str], sources: dict) -> list[dict]:
    return [sources[url] for url in dict.fromkeys(urls) if url in sources]


def incoming_highlights(
    insights: list[Insight], quotes: dict, original: str, english: str | None, sources: dict,
) -> list[dict]:
    def has_company_source(insight):
        return any(sources[url].get("kind") == "company_web" for url in insight.source_urls if url in sources)

    def fits(span, language, text):
        size = len(span["quote"])
        for item in selected:
            previous = item[language]
            if previous is None:
                continue
            if span["start_offset"] < previous["end_offset"] and previous["start_offset"] < span["end_offset"]:
                return False
            size += len(previous["quote"])
        return size <= len(text) * MAX_COVERAGE

    selected = []
    # Company evidence takes precedence if another candidate covers the same name.
    for insight in sorted(insights, key=has_company_source, reverse=True):
        pair = quotes[insight.quote]
        original_span = excerpt_span(original, pair["original"]["quote"])
        if not original_span or not fits(original_span, "original", original):
            continue
        english_span = None
        if english is not None and pair["english"] is not None:
            english_span = excerpt_span(english, pair["english"]["quote"])
            if english_span and not fits(english_span, "english", english):
                continue
        selected.append({
            "id": pair["id"], "original": original_span, "english": english_span,
            "rationale": insight.rationale, "sources": source_details(insight.source_urls, sources),
        })
        if len(selected) == 6:
            break
    return selected


def reply_highlights(draft: Draft, original_reply: str, english_reply: str) -> dict[int, dict]:
    localized = draft.localized
    if localized and (localized.highlights is None or len(localized.highlights) != len(draft.statements)):
        return {}
    selected = {}
    marked_original = marked_english = 0
    for index, statement in enumerate(draft.statements):
        english_span = excerpt_span(statement.statement, statement.highlight)
        if not english_span or statement.highlight == statement.statement:
            continue
        original_span = english_span
        if localized:
            original_text = localized.statements[index]
            original_span = excerpt_span(original_text, localized.highlights[index])
            if not original_span or original_span["quote"] == original_text:
                continue
        original_size = len(original_span["quote"])
        english_size = len(english_span["quote"])
        if (marked_original + original_size > len(original_reply) * MAX_COVERAGE
                or marked_english + english_size > len(english_reply) * MAX_COVERAGE):
            continue
        selected[index] = {"original": original_span, "english": english_span}
        marked_original += original_size
        marked_english += english_size
        if len(selected) == 4:
            break
    return selected
