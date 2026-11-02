"""Automatic quality checks for a finished report: did the research reach the breadth and rigour it promises?

Computed from what the report stores, so it works for every report (old ones too) without another model call.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass

from newsmachine.core.config import Settings
from newsmachine.core.models import Perspective, Report

SUMMARY_WORDS = 80


@dataclass
class Check:
    name: str
    ok: bool
    detail: str


OWNER_LV = {"state": "valsts", "public": "sabiedriskie", "private": "privātie", "nonprofit": "bezpeļņas"}


def check_report(report: Report, perspectives: list[Perspective], settings: Settings, language: str = "en") -> dict:
    data = report.data or {}
    stories = data.get("stories", [])
    if not stories:  # a "nothing new" report has nothing to measure
        return {"score": None, "checks": []}
    dossiers = data.get("dossiers", [])
    claims = data.get("claims", [])
    sources = data.get("sources", [])

    countries = {p.country for p in perspectives if p.country}
    outlets = {p.outlet_name for p in perspectives}
    regions = {p.region for p in perspectives if p.region}
    by_outlet_owner = {p.outlet_name: p.ownership for p in perspectives}
    owners = Counter(o for o in by_outlet_owner.values() if o)
    state_share = owners.get("state", 0) / max(1, len(by_outlet_owner))
    per_story = [len(d.get("sources", [])) for d in dossiers] or [0]
    story_keys = {s.get("key") for s in stories}
    claimed = {c.get("story_key") for c in claims}
    confirmed = sum(1 for c in claims if c.get("status") == "confirmed")
    summary_words = len((report.tldr or "").split())
    min_countries = min(10, settings.target_countries)
    min_outlets = max(10, settings.target_outlets // 2)

    lo, hi = min(per_story), max(per_story)
    if language == "lv":
        checks = [
            Check("Valstis", len(countries) >= min_countries,
                  f"izdevumi no {len(countries)} valstīm (mērķis: {min_countries}+)"),
            Check("Izdevumi", len(outlets) >= min_outlets, f"citēti {len(outlets)} izdevumi (mērķis: {min_outlets}+)"),
            Check("Reģioni", len(regions) >= 4, f"{len(regions)} pasaules reģioni (mērķis: 4+)"),
            Check("Mediju dažādība", len(owners) >= 3,
                  f"{len(owners)} īpašnieku veidi: " + ", ".join(f"{n} {OWNER_LV.get(o, o)}" for o, n in owners.most_common())),
            Check("Valsts mediji", 0 < state_share <= 0.5,
                  f"{state_share:.0%} izdevumu pieder valstij (mērķis: ir, bet ne vairāk kā puse)".replace("%", " %")),
            Check("Dziļums katram stāstam", lo >= settings.sources_per_story,
                  f"katram stāstam izlasīti {lo}–{hi} izdevumi (mērķis: {settings.sources_per_story}+)"),
            Check("Pārbaudītie apgalvojumi", story_keys <= claimed,
                  f"{len(claims)} apgalvojumi, {confirmed} apstiprināti neatkarīgos avotos; "
                  f"{len(story_keys - claimed)} stāsti bez pārbaudīta apgalvojuma"),
            Check("Atsauces", len(sources) >= 2 * len(stories),
                  f"{len(sources)} numurēti avoti {len(stories)} stāstiem"),
            Check("Kopsavilkuma garums", summary_words <= SUMMARY_WORDS,
                  f"{summary_words} vārdi angļu oriģinālā (mērķis: ne vairāk kā {SUMMARY_WORDS}, lai ietilptu tālruņa ekrānā)"),
        ]
        passed = sum(c.ok for c in checks)
        return {"score": round(100 * passed / len(checks)), "passed": passed, "total": len(checks),
                "checks": [asdict(c) for c in checks]}

    checks = [
        Check("Countries", len(countries) >= min_countries,
              f"papers from {len(countries)} countries (aim: {min_countries}+)"),
        Check("Outlets", len(outlets) >= min_outlets, f"{len(outlets)} papers quoted (aim: {min_outlets}+)"),
        Check("Regions", len(regions) >= 4, f"{len(regions)} world regions (aim: 4+)"),
        Check("Media mix", len(owners) >= 3,
              f"{len(owners)} kinds of owner: " + ", ".join(f"{n} {o}" for o, n in owners.most_common())),
        Check("State media", 0 < state_share <= 0.5,
              f"{state_share:.0%} of papers are state-run (aim: present, at most half)"),
        Check("Depth per story", lo >= settings.sources_per_story,
              f"{lo}–{hi} outlets read per story (aim: {settings.sources_per_story}+)"),
        Check("Claims checked", story_keys <= claimed,
              f"{len(claims)} claims, {confirmed} confirmed by independent sources; "
              f"{len(story_keys - claimed)} stories without a checked claim"),
        Check("Citations", len(sources) >= 2 * len(stories), f"{len(sources)} numbered sources for {len(stories)} stories"),
        Check("Summary length", summary_words <= SUMMARY_WORDS,
              f"{summary_words} words (aim: at most {SUMMARY_WORDS}, to fit a phone screen)"),
    ]
    passed = sum(c.ok for c in checks)
    return {"score": round(100 * passed / len(checks)), "passed": passed, "total": len(checks),
            "checks": [asdict(c) for c in checks]}
