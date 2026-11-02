# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

React + TypeScript + Vite in `frontend/`, built to static files that the FastAPI backend serves (chosen by the
owner, matching PLAN.md). MapLibre GL JS with local Natural Earth data for the world map, no tile service or API key.

## Users

The owner and a few people they share access with (family or colleagues), each on their own device unlocked by a
one-time 4-character code. They read the same reports. Mostly on an iPhone, in the home-screen app, opened from
the morning notification; desktop is secondary, used for longer reading and the world map.

## Product Purpose

A self-hosted news station. Each user-defined topic (what to research, send time, daily or weekly) is researched
by DeepSeek across the world's press shortly before its send time, then delivered as a briefing: a general report
plus a world map of outlets showing what different countries and media systems say about each story. News already
covered in the previous period is left out unless there is an update. Success is a reader who, in a few minutes,
knows what happened, how confident to be in each claim, and how the story is told in Seoul, Pyongyang, Beijing,
Moscow, Washington and elsewhere.

## Positioning

Wide and deep, not fast: every report is built from thousands of screened headlines and hundreds of read articles
from 30+ countries, including state media of Russia, China and North Korea reached through Tor. Claims carry
corroboration status (confirmed, single-source, contested, state-media-only), and the map makes framing differences
the product rather than noise.

## Operating Context

- Morning ritual: a push notification at the send time; tap opens the report in the home-screen app.
- Research runs take 30–60 minutes and can be watched live; the reader waits rather than getting a shallower report.
- Reports are long (thousands of words, 100+ cited sources), so scanning, jumping and returning matter.
- History accumulates daily; reports can be pinned, marked read, deleted, and stories followed across reports.
- Self-hosted on a Windows server behind HTTPS; reached from the public internet.

## Capabilities and Constraints

- Topics: name, research instructions, cadence (daily, or weekly with a weekday), send time, timezone, pause, run now.
- Reports: title, TL;DR, markdown body with numbered citations, stories marked NEW or UPDATE, claims with
  confidence, per-region perspectives, blindspots, sources, coverage stats, token cost.
- Map data: per outlet per story — outlet, country, region, coordinates, ownership (public / private / state /
  nonprofit), reliability (high / mixed / low), language, headline, framing summary, stance, link.
- Runs: queued / running / succeeded / failed, current stage of nine, an event trace of model turns and tool calls,
  token usage and cost.
- Notifications: per-device web push, test send, delivery log; devices list with revoke; one-time pairing code.
- English only. No user accounts or passwords: access is per device.

## Brand Commitments

Name: NewsMachine. Existing icon: a globe with a red-orange dot. Voice: plain, precise, newsroom-calm; reports
attribute every claim and never editorialise.

## Evidence on Hand

- Real report R1 (Korean Peninsula, 2026-11-02) in `data/newsmachine.db`: 8 stories, 72 claims, 159 sources,
  263 perspectives from 112 outlets in 17 countries.
- Outlet registry of 154 outlets in 68 countries: `backend/newsmachine/sources/outlets.yaml`.
- No testimonials, users or press exist; never fabricate them.

## Product Principles

1. Depth over speed: show how much was read, never trade it for brevity in research.
2. Attribution is visible: every claim links to who said it, and state media is labelled as such.
3. The world's view is the point: framing differences between regions are first-class, not a footnote.
4. Calm on a phone: the morning briefing must be readable one-handed in minutes, with depth one tap away.
5. Nothing repeats: only what is new or updated since the last report earns the reader's attention.

## Accessibility & Inclusion

WCAG 2.2 AA. Readable at phone width with dynamic type; map information is also available as a list, never colour
alone (ownership and confidence carry text labels).
