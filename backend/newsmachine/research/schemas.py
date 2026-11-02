"""Structured outputs of each research stage. The model returns them through a `submit` tool call,
and they are validated here before the pipeline moves on."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


# ── Stage 0: brief ─────────────────────────────────────────────────────────

class CountryAngle(BaseModel):
    code: str = Field(description="ISO 3166 alpha-2 code")
    why: str = Field(description="Why this country's media matters for the topic (involved party, regional power, neutral observer…)")


class SearchQuery(BaseModel):
    terms: str = Field(description='Search terms, e.g. ("North Korea" OR DPRK) missile. Use the target country\'s language.')
    country: str | None = Field(None, description="Country market / source country to search (ISO alpha-2)")
    language: str | None = Field(None, description="Restrict to this language (ISO 639-1)")


class ResearchBrief(BaseModel):
    focus: str = Field(description="One paragraph: precisely what this report must cover, based on the user's instructions")
    key_questions: list[str] = Field(min_length=3, description="Questions the report should answer")
    entities: list[str] = Field(description="People, organisations, places, programmes to track")
    countries: list[CountryAngle] = Field(min_length=5, description="Countries whose media perspective to collect")
    queries: list[SearchQuery] = Field(min_length=8, description="Discovery queries: mix languages and source countries")
    keywords: list[str] = Field(min_length=5, description="Short headline keywords incl. translations (ru/zh/ko/ar/…) for filtering feeds")
    outlets: list[str] = Field(min_length=10, description="Registry outlet ids whose feeds to read (mix of ownership types and regions)")


# ── Stage 2: discovery ─────────────────────────────────────────────────────

class DiscoverySummary(BaseModel):
    notes: str = Field(description="What was searched and what the landscape of coverage looks like")
    gaps: list[str] = Field(default_factory=list, description="Perspectives that could not be found, and why")


# ── Stage 3: clustering & triage ───────────────────────────────────────────

class StoryCluster(BaseModel):
    key: str = Field(description="Short unique slug for this story, e.g. 'nk-missile-test'")
    title: str
    summary: str = Field(description="2-3 sentences: what happened")
    status: Literal["new", "update", "covered"] = Field(
        description="new = not reported before; update = reported before but with real new developments; covered = nothing new")
    matched_story_id: int | None = Field(None, description="S<n> id from memory (number only) for update/covered")
    what_changed: str | None = Field(None, description="For updates: exactly what is new since the last report")
    importance: int = Field(ge=1, le=5, description="5 = major development")
    article_ids: list[int] = Field(min_length=1, description="Candidate article ids (numbers only, from A<n>) about this story")


class ClusterResult(BaseModel):
    stories: list[StoryCluster]


# ── Stage 4: deep read ─────────────────────────────────────────────────────

class Fact(BaseModel):
    statement: str
    evidence_ids: list[int] = Field(min_length=1, description="Evidence numbers (from E<n>) supporting it")


class SourceNote(BaseModel):
    evidence_id: int = Field(description="Evidence number (from E<n>)")
    stance: str = Field(description="Short label of how the outlet frames it, e.g. 'blames US-ROK drills', 'alarmed', 'celebratory'")
    summary: str = Field(description="1-2 sentences in English: what this outlet says and how it frames the story")
    key_claims: list[str] = Field(default_factory=list)
    notable_quote: str | None = Field(None, description="Short quote (translated if needed) that captures the framing")
    outlet_name: str | None = Field(None, description="Outlet name, when the evidence header shows only a domain (unregistered)")
    outlet_country: str | None = Field(None, description="ISO alpha-2 country where the outlet is based, for unregistered outlets")
    outlet_ownership: Literal["public", "state", "private", "nonprofit"] | None = Field(
        None, description="Ownership of an unregistered outlet, from your knowledge")


class StoryDossier(BaseModel):
    story_key: str
    facts: list[Fact] = Field(min_length=1)
    sources: list[SourceNote] = Field(min_length=2, description="One note per outlet read")
    open_questions: list[str] = Field(default_factory=list)


# ── Stage 5: verification ──────────────────────────────────────────────────

class Claim(BaseModel):
    story_key: str
    statement: str
    status: Literal["confirmed", "single_source", "state_media_only", "contested", "unverified"]
    evidence_ids: list[int]
    explanation: str = Field(description="Why this status: which independent sources agree or disagree")


class ClaimsResult(BaseModel):
    claims: list[Claim]


# ── Stage 6: perspectives ──────────────────────────────────────────────────

class RegionAngle(BaseModel):
    region: str = Field(description="Region key, e.g. east_asia")
    summary: str = Field(description="How media in this region broadly frames the topic, noting differences between outlets")
    evidence_ids: list[int] = Field(default_factory=list)


class Blindspot(BaseModel):
    description: str = Field(description="What some media are not reporting or are downplaying")
    regions: list[str] = Field(default_factory=list)


class PerspectivesResult(BaseModel):
    regions: list[RegionAngle]
    blindspots: list[Blindspot] = Field(default_factory=list)
    consensus: str = Field(description="What nearly everyone agrees on")
    fault_lines: str = Field(description="Where narratives diverge most sharply, and between whom")


# ── Stage 7/8: report ──────────────────────────────────────────────────────

class ReportDraft(BaseModel):
    title: str = Field(description="Headline for the whole briefing")
    tldr: str = Field(description="2-3 sentences, at most 80 words, summarising all the news; shown first in the app")
    markdown: str = Field(description="Full report body in Markdown, citing evidence as [E12]")


class StoryText(BaseModel):
    key: str = Field(description="Story key, as given")
    text: str = Field(description="The story itself in 70-130 words: established facts cited as (E12, E15); claims attributed")


class SectionNote(BaseModel):
    id: str = Field(description="Section item id, as given (R:<region>, F1, C, B1, …)")
    headline: str = Field(description="The gist in at most 12 words: concrete (who says what), no citations")
    worth_reading: bool = Field(description="True only for the few items that matter most for today's news")
    why: str | None = Field(None, description="For worth_reading items: why it matters today, at most 20 words")
    changed: str | None = Field(None, description="How this differs from the previous report, at most 20 words; "
                                                  "null if nothing notable changed or there is no previous report")


class Digest(BaseModel):
    title: str = Field(description="Headline for the whole briefing")
    tldr: str = Field(description="2-3 sentences, at most 80 words, summarising all the news; no citations")
    stories: list[StoryText] = Field(description="One text per story, same keys")
    notes: list[SectionNote] = Field(description="One note per section item, same ids")
    watch: list[str] = Field(min_length=1, max_length=4, description="2-4 concrete things to watch next, one sentence each")


class DigestReview(BaseModel):
    ok: bool
    issues: list[str] = Field(default_factory=list)
    stories: list[StoryText] = Field(default_factory=list, description="Corrected texts, only for stories that needed fixing")
    tldr: str | None = Field(None, description="Corrected summary, only if it needed fixing")
    watch: list[str] | None = Field(None, description="Corrected watch list, only if it needed fixing")
