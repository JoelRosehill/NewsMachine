"""The briefing layer: section ids the web app can match, citation clean-up, export and translation segments."""

from newsmachine.core.models import Report
from newsmachine.research.digest import _strip_unknown, cited_ids, render_markdown, section_items
from newsmachine.research.translate import segments_for, translated_data

VIEWS = {
    "regions": [{"region": "east_asia", "summary": "Seoul is alarmed (E3)."}],
    "fault_lines": "1) Pyongyang blames drills (E4). 2) Washington blames Pyongyang (E5).",
    "consensus": "A missile flew (E3).",
    "blindspots": [{"description": "Nobody asks Tokyo.", "regions": []}],
}
DATA = {
    "stories": [{"key": "s1", "title": "Missile", "status": "new", "summary": "early", "text": "It flew (E3, E9)."}],
    "claims": [{"story_key": "s1", "statement": "x", "status": "confirmed", "evidence_ids": [4], "explanation": "y"}],
    "perspectives": VIEWS,
    "digest": {"notes": [{"id": "R:east_asia", "headline": "Seoul alarmed", "worth_reading": True,
                          "why": "first launch", "changed": None}], "watch": ["The UN vote (E5)."]},
    "sources": [{"n": 1, "evidence_id": 3, "url": "https://a.example/1", "title": "t", "outlet": "Yonhap",
                 "country": "KR", "ownership": "public"}],
    "markdown_generated": True,
}


def test_section_ids_match_the_web_app():
    assert [i for i, _k, _t in section_items(VIEWS)] == ["R:east_asia", "F1", "F2", "C", "B1"]


def test_unknown_citations_are_dropped_cleanly():
    assert _strip_unknown("It flew (E3, E9). Then [E9] more (E9).", {3}) == "It flew (E3). Then more."


def test_cited_ids_follow_reading_order():
    assert cited_ids(DATA) == [3, 9, 4, 5]


def test_export_is_built_from_the_parts():
    text = render_markdown(DATA)
    assert "**NEW** It flew [1](https://a.example/1)." in text
    assert "## What to watch\n\n- The UN vote." in text
    assert "1. **Yonhap** (South Korea, public)" in text
    lv = render_markdown(DATA, "lv")
    assert "## Kā to redz pasaule" in lv and "**Austrumāzija.**" in lv


def test_translation_covers_the_briefing_and_skips_generated_markdown():
    report = Report(title="T", tldr="t", markdown="## The stories\n\nlong", data=DATA)
    segments = segments_for(report, [])
    assert not any(k.startswith("md.") for k in segments)
    assert segments["data.stories.0.text"] == "It flew (E3, E9)."
    assert segments["data.digest.notes.0.headline"] == "Seoul alarmed"
    assert segments["data.digest.watch.0"] == "The UN vote (E5)."
    out = translated_data(DATA, {"data.digest.watch.0": "ANO balsojums (E5).", "data.digest.notes.0.why": "pirmais"})
    assert out["digest"]["watch"] == ["ANO balsojums (E5)."] and out["digest"]["notes"][0]["why"] == "pirmais"
