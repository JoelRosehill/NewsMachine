---
version: 1
slug: "frontend-src"
primary_target: "frontend/src"
related_targets: []
---

# NewsMachine app (frontend/src)

Scope: the whole web app — briefings home, report reader, world map, archive, topics, run inspector, settings, and
the public share clipping at `/share/<token>`.
Mode: Read for the report, map and share clipping (the reader understands what the world says); Operate for topics,
archive, inspector and settings. Phone-first (iPhone home-screen app), desktop secondary.

Audience and job: the owner and a few people they share codes with, plus guests who arrive by a topic's own guest
link and can switch push notifications on per topic they can read, opening the morning report from a "report is
ready" notification. First screen of a report = the general summary of all news; one tap for the full
report and for each outlet's take. One map per report, filterable by story, region and ownership.
Must not feel dashboard-like (no metric tiles, chart walls or monitoring-tool chrome).

## Direction contract

THESIS: The briefing is a foreign-press review: every claim sits under the name of the paper that printed it. Refuses
the category default of a card feed with thumbnails and a tab of metrics.

OWN-WORLD: Newsprint white ground (ink-black in dark mode), black Caslon text, press red folio bars as section
openers, outlet names set like small mastheads (Caslon small caps) with a Franklin caps dateline "Pyongyang · state",
ownership as a coloured dot and word in the dateline (state red, public blue, private graphite, nonprofit green), the same dot as the map pin,
double rules closing the lead. No cards, no shadows, no rounded tiles.

STORY: The reader learns what happened across all stories in one paragraph, sees which stories are new or updated,
opens a story to read who said what, and trusts claims because each carries its corroboration status and sources.

SHARE: a story or the briefing summary opened from a `/share/<token>` link is the same paper as a read-only clipping —
Press Red folio, Caslon headline, rules and outlet links, an Open Graph preview — with no app chrome and no sign-in.

FIRST VIEWPORT: Phone: red folio (PRESS REVIEW · date) at top; Caslon
headline with a byline of paper and country counts; the summary in a calm serif lead; double rule; then the story index (NEW/UPDATE, headline) with the first
story's clippings beginning below. The topic name rides in the folio, never as a kicker. Bottom: "All N papers on the map" and the standard tab bar.

FORM: Foreign Press Review, candidate 1 of my ordered list (IMPECCABLE'S PICK, chosen by the owner over the rolled
Wire Desk). seed:2294a33ab6790ba3

Signature interaction: tapping a story opens it in place (one disclosure gesture) into its clippings — masthead line,
dateline, framing summary, link — grouped by region; the map's bottom sheet uses the same clipping.
Motion grammar: short (180 ms) height and opacity reveals only; no parallax, no decorative motion.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance

## Unresolved

- Unlock page stays a static HTML page served by the backend; it adopts the same tokens.
