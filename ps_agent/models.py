"""Structured model outputs and evidence checks."""

import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, create_model

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Output(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ResearchPlan(Output):
    company: Text | None
    message_language: Text
    reply_language: Text
    public_referral_topic: Text | None
    knowledge_queries: Annotated[list[Text], Field(min_length=1, max_length=4)]


class Explanation(Output):
    rationale: Text
    source_urls: list[Text]


class Insight(Explanation):
    quote: str
    potential_answers: Annotated[list[Text], Field(min_length=1)]


class Assessment(Explanation):
    request_class: Text
    ps_services: list[Text]
    insights: list[Insight]


def assessment_schema(request_classes: list[str], service_names: list[str]) -> type[Assessment]:
    return create_model(
        "CatalogAssessment",
        __base__=Assessment,
        request_class=(Literal[*request_classes], ...),
        ps_services=(list[Literal[*service_names]], ...),
    )


class Statement(Explanation):
    statement: Text
    email_quotes: list[str]
    highlight: str | None = None


class LocalizedDraft(Output):
    subject: Text | None
    greeting: Text
    statements: Annotated[list[Text], Field(min_length=1)]
    closing: Text
    highlights: list[str | None] | None = None


class Draft(Output):
    greeting: Text
    statements: Annotated[list[Statement], Field(min_length=1)]
    localized: LocalizedDraft | None = None


class Review(Output):
    weak_points: list[Text]
    knowledge_queries: Annotated[list[Text], Field(max_length=3)]
    official_web_topic: Text | None


class TranslatedQuote(Output):
    id: Text
    quote: str


class EmailTranslation(Output):
    english_text: str
    quotes: list[TranslatedQuote]


class ReplyTranslation(Output):
    text: str


def quote_location(quote: str, email: str) -> dict:
    if not quote.strip():
        raise ValueError(f"Quote is missing from the source text: {quote!r}")
    offset = email.find(quote)
    if offset >= 0:
        location = {"quote": quote}
        if email.find(quote, offset + 1) < 0:
            location.update(start_offset=offset, end_offset=offset + len(quote))
        return location

    # Models may flatten hard line breaks. Recover the exact source slice only
    # when the whitespace-insensitive match identifies a single occurrence.
    pattern = re.compile(r"\s+".join(re.escape(part) for part in quote.split()))
    match = pattern.search(email)
    if match is None:
        raise ValueError(f"Quote is missing from the source text: {quote!r}")
    if pattern.search(email, match.start() + 1) is not None:
        raise ValueError(f"Quote matches multiple locations in the source text: {quote!r}")
    return {"quote": match[0], "start_offset": match.start(), "end_offset": match.end()}


def check_sources(urls: list[str], sources: list[dict]) -> None:
    unknown = set(urls) - {item["url"] for item in sources}
    if unknown:
        raise ValueError(f"URLs are absent from this run's sources: {sorted(unknown)}")


def check_draft(draft: Draft, email: str, sources: list[dict]) -> None:
    for item in draft.statements:
        item.email_quotes = [quote_location(quote, email)["quote"] for quote in item.email_quotes]
        check_sources(item.source_urls, sources)
        for url in re.findall(r"https?://[^\s<>\])]+", item.statement):
            # Collected URLs can contain query strings and end with slashes.
            if url not in item.source_urls and url.rstrip(".,;:") not in item.source_urls:
                raise ValueError(f"Customer-facing link lacks source evidence: {url}")


def is_english_language(language: str) -> bool:
    value = language.strip().casefold().replace("_", "-")
    return (
        value in {"eng", "american english", "british english", "canadian english", "australian english"}
        or re.fullmatch(r"en(?:-[a-z]{2,8}|-\d{3})*", value) is not None
        or re.fullmatch(r"english(?: \((?:[a-z]{2,3}|united states|united kingdom)\))?", value) is not None
    )


def check_localization(draft: Draft, reply_language: str, preserve_subject: bool) -> None:
    localized = draft.localized
    if is_english_language(reply_language):
        if localized is not None:
            raise ValueError("An English email uses the English draft for both copies")
        return
    if localized is None:
        raise ValueError(f"A {reply_language} draft is required")
    if (localized.subject is None) != preserve_subject:
        raise ValueError("Provide a translated subject only when the original subject is absent")
    if any(len(part.splitlines()) != 1 for part in (
        localized.greeting, localized.closing, localized.subject or "Re:",
    )):
        raise ValueError("The subject, greeting and closing must each fit on one line")
    if len(localized.statements) != len(draft.statements):
        raise ValueError("Provide exactly one translation for every English statement")
    for english, translation in zip(draft.statements, localized.statements, strict=True):
        if english.statement.startswith("- ") != translation.startswith("- "):
            raise ValueError("Preserve the English draft's bullet formatting")
        urls = r"https?://[^\s<>\])]+"
        english_links = set(re.findall(urls, english.statement))
        translated_links = set(re.findall(urls, translation))
        if {url.rstrip(".,;:!?。！？、，") for url in english_links} != {
            url.rstrip(".,;:!?。！？、，") for url in translated_links
        }:
            raise ValueError("Preserve the exact links in each translated statement")
