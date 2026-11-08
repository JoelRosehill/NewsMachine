# NewsMachine — Build Plan

A self-hosted, DeepSeek-powered news station. You define topics; on schedule it researches the
topic across the world's press (including Russian, Chinese and North/South Korean outlets via Tor),
writes a briefing, sends it to you, and lets you explore *who said what* on a world map.

Research date: 2026-11-02.

## Progress
- **M1 Foundation — done** (commit 930d2e0).
- **Shorter reports (0.7.0) — built.** The long written report and its QA rewrite are replaced by a briefing step
  (`research/digest.py`): researched story texts, a gist per regional view / fault line / consensus / blindspot with
  the day's picks (`worth_reading`, `why`, `changed` vs the previous report), what to watch, then a proofread that
  returns only fixes. The report page boxes each story in red, folds the outlets and claims, drops the duplicate
  story list, and folds every section item to its gist. Sources now cover every citation on the page; the Markdown
  export is generated from the parts. `newsmachine digest <id>` adds the new layer to older reports.
- **Per-topic guest links and public shares (0.9.0) — built.** Each topic has its own public guest link
  (`/guest/<token>`) with its own rotate and revoke actions; a guest device sees only the topics whose links it
  opened, and each guest can switch push notifications on per shared topic. Any story or the briefing summary has
  a Share button that makes a fixed public `/share/<token>` clipping — story text, claims with outlet links and
  takes, or the briefing summary with its story list — readable without a code even when the topic is not shared,
  previewed with Open Graph tags, and revoked only by deleting the report.
- **Guests (0.8.0) — built, replaced by per-topic links in 0.9.0.** One lasting global guest link (any number of
  people, no code, no expiry; renewable) under Settings. Guest devices are read-only and see only topics marked
  "Show to guests"; the server allows guests a fixed list of read calls and filters topics and reports to shared
  ones.
- **Latvian by default (0.7.1) — built.** New and existing devices start in Latvian; English is a per-device
  choice under Settings.
- **Latvian and phone setup (0.6.0) — built.** Per-device language (en/lv): hand-translated interface
  (`frontend/src/lib/lv.ts`), reports translated by DeepSeek into `report_translations` (segments laid over the
  English, citations checked, resumable), early translation of new reports for Latvian devices with the
  notification held until it is done, Latvian notifications and quality checks. Setup guide (`/setup`) for
  iPhone, Android and computers; Android install prompt and monochrome badge; one-time pairing links
  (`pairing_tokens`) sign in the iPhone home-screen app without a second code. Not verified on a real iPhone
  or Android phone yet (the pairing start address depends on iOS reading the manifest's start URL or the page
  address; both carry the link).
- **M5 Hardening & ops — done** (commit 8e9c559). Resumable runs (stage checkpoints in `run_checkpoints`, per-story deep reads, cost
  carried across attempts); `scripts/supervise.ps1` restart loop run by a "NewsMachine" scheduled task (at startup +
  5-minute keep-alive, S4U as the user) via `scripts/service.ps1`; Tor tied to the server with a Windows job object;
  daily SQLite online backups (14 kept) and pruning of raw material after 30 days; rotating log file; automatic
  per-report quality checks (`research/quality.py`, shown in the report and `newsmachine quality`); spending totals
  in Settings. Not done: live evaluations on 3 fixed topics (each costs a real run) and the "several days unattended"
  soak, which needs calendar time.
- **M4 Frontend — done** (commit fd47f7d). React + TypeScript + Vite app in `frontend/`, served by FastAPI as a single-page app.
  Impeccable installed in the project; PRODUCT.md from an owner interview; visual direction chosen on Impeccable's
  decision page: "Foreign Press Review" (owner's pick over the rolled "Wire Desk"). Screens: briefings, report
  (summary first, stories open in place into per-outlet clippings grouped by region, claims with corroboration
  labels, regional views, fault lines, blindspots, full report), world map (MapLibre + Natural Earth 110m from
  `world-atlas`, pins grouped by city with an ownership ring, bottom sheet, list view, story/region/ownership
  filters), archive (search, unread/pinned, topic), topics (editor, story threads, runs), run inspector
  (stages, cost, live log), settings (notifications, devices, pairing code, research facts).
  Changes: notifications now only say the report is ready (owner's request); new APIs for search, Markdown
  export, story threads and run details.
- **M3 HTTPS + PWA + Web Push — done** (commit 55105c6). Changes from the original plan:
  - Ports 80/443 on this server already belong to the RawBoard HTTPS proxy (Caddy, Windows service, LocalService).
    A second Caddy can't bind them, so `scripts/https.ps1` adds NewsMachine as one more site block in that
    Caddyfile (backup, validate, reload). `-StandaloneCaddyfile` covers machines without a Caddy.
  - The iPhone home-screen app has its own cookie jar, so an unlocked device can show the current one-time code
    (*Add another device*) instead of making you read `access-code.txt` on the server.
  - VAPID uses the RFC 8292 `vapid t=…,k=…` scheme (py_vapid `Vapid02`), which Apple's push service expects.
  - Failed runs also notify (short failure notice). Reports finished early are held until the send time.
- **M2 Intelligence core — done** (commit 4148567). Changes from the original plan, found while building:
  - **Bing News RSS by country market** (`news_search`) was added as the main discovery tool, because GDELT
    rate-limits this server hard (429s even at 12 s spacing). GDELT stays, behind a circuit breaker.
  - mcp 2.x renamed FastMCP to `MCPServer`; the orchestrator connects in-process, and `newsmachine mcp` serves stdio.
  - RT and Izvestia use certificates from Russia's national CA. Turning off certificate checks was declined, so they are
    covered via search snippets and other outlets.
  - Runs record their owner and a heartbeat, so a server restart never takes over a run another process is executing.

---

## 1. Research findings that shape the design

### 1.1 DeepSeek model ("flash v4 1017 max")
- API model id: **`deepseek-flash`** → currently `DeepSeek-V4.1-Flash-1017`. (`deepseek-v4-flash` is a legacy alias routing to the same model.)
- 1M context, 384K max output, tool calls, JSON output, OpenAI-compatible endpoint `https://api.deepseek.com`.
- **"max"** = reasoning effort: `reasoning_effort="max"` + `extra_body={"thinking":{"type":"enabled"}}`.
- With tools + thinking, every assistant turn's `reasoning_content` **must be sent back** on later calls, or the API returns 400. The agent loop keeps full message objects.
- Price: $0.30 in / $1.20 out per 1M tokens at peak, half off-peak; cache hits ~$0.006. A deep run (≈300–600K tokens) costs roughly $0.10–0.50.
- DeepSeek also sells server-side **Search** / **Fetch** endpoints ($0.75 per 1K calls). Used as one extra discovery tool, not the backbone.

### 1.2 What makes news research "high quality and wide"
Common methods (Ground News "blindspot", GDELT-based media monitoring, academic factuality work) come down to:
1. **Wide discovery across countries and languages.** Search in the languages of the countries involved, not only English.
2. **Source tiering.** Wire services (Reuters/AP/AFP) and newspapers of record are treated differently from state outlets and partisan sites. Each outlet carries a profile with ownership (public / private / state-controlled), country, language and reliability tier.
3. **Corroboration.** A factual claim is "confirmed" only when ≥2 *independent* sources report it (different owners, ideally different countries). Claims that appear only in state media are labelled as such, not dropped.
4. **Framing comparison.** The same event described by Moscow, Beijing, Pyongyang, Seoul, Washington, Brussels and others is the *product*, not noise.
5. **Blindspots.** Things a region is *not* covering get reported too.

Data sources chosen:
| Source | Why |
|---|---|
| **GDELT DOC 2.0 API** (free, no key) | Monitors world news in 65+ languages, filterable by `sourcecountry:` / `sourcelang:`. Best single tool for "what does country X say". |
| **Curated outlet registry** (our own, ~150 outlets, RSS + site search) | Guarantees coverage of key outlets per region, with coordinates for the map and a tor flag. |
| **DeepSeek Search/Fetch** | Fills gaps for niche topics. |
| **Reliability datasets** — [idiap/News-Media-Reliability](https://github.com/idiap/news-media-reliability) (Apache-2.0), [news_media_bias_and_factuality](https://huggingface.co/datasets/sergioburdisso/news_media_bias_and_factuality) | Seed reliability/factuality labels for unknown domains GDELT surfaces. |

### 1.3 Foreign / restricted outlets via Tor
- Sites like `kcna.kp`, `rodong.rep.kp`, TASS, RIA, RT and some Chinese outlets are geo-blocked, sanction-blocked or unreliable from EU IPs, or block datacenter IPs.
- A local **Tor** process (SOCKS5 `127.0.0.1:9050`, control port for `NEWNYM`) is used by the fetch tool. Per-outlet policy: `direct` → `tor` → `tor+exit-country` (e.g. `ExitNodes {ru}` style circuits through a second Tor instance when a site only serves domestic IPs). Fall back automatically when one route fails.
- Always `socks5h://` so DNS also goes through Tor.

### 1.4 Design: Impeccable
[pbakaus/impeccable](https://github.com/pbakaus/impeccable) (Apache-2.0) is a design skill for AI coding tools: `init` → `PRODUCT.md`, `document` → `DESIGN.md`, then `critique`, `audit`, `polish`, etc. It gets installed into this project (`npx impeccable install`) and used for every UI milestone. Target aesthetic: calm, editorial, minimal, newsroom typography, dark and light.

### 1.5 Open-source pieces to reuse (adapted, not copied blindly)
| Need | Library |
|---|---|
| MCP server/client | official `mcp` Python SDK (FastMCP) |
| Article extraction | `trafilatura` (best-in-class main-text extraction, multilingual) |
| RSS | `feedparser` |
| GDELT | `gdeltdoc` client (or a thin wrapper of our own) |
| Tor control | `stem` |
| Scheduling | `APScheduler` (cron + date triggers, persisted jobs) |
| Story dedupe | `rapidfuzz` + DeepSeek-written story fingerprints (no heavy vector DB needed) |
| Map | **MapLibre GL JS** + local Natural Earth GeoJSON (no API key, no external tile dependency) |
| Frontend | React + Vite + TypeScript, TanStack Query |

---

## 2. Architecture

```
                    ┌──────────────────────── NewsMachine (one host) ────────────────────────┐
 iPhone PWA ─HTTPS─► Caddy ─►  FastAPI ── serves SPA + REST API ── access-code gate (cookie session)  │
        ▲            │     │                                                                    │
        │            │  Scheduler (APScheduler) ── fires at send_time − 30 min                 │
        │            │     │                                                                    │
 Web Push (VAPID) ◄──┤  Research Orchestrator  (fixed stage pipeline, depth-first)             │
                     │     │   each stage = DeepSeek agent loop with a stage-specific toolset   │
                     │     ▼                                                                    │
                     │  MCP client ⇄ NewsMachine MCP server ("the brain's hands")              │
                     │                 ├─ gdelt_search / gdelt_timeline                         │
                     │                 ├─ registry_feeds (RSS per country/outlet)               │
                     │                 ├─ web_search (DeepSeek Search)                          │
                     │                 ├─ fetch_article (direct / Tor / Tor-exit-country)       │
                     │                 ├─ source_profile (ownership, tier, coordinates)         │
                     │                 ├─ memory_search (past stories & reports for the topic)  │
                     │                 └─ notebook_* (scratchpad: save evidence, claims, clusters)│
                     │  SQLite (topics, runs, reports, stories, sources, evidence, map pins)   │
                     │  Tor daemon(s)                                                           │
                     └──────────────────────────────────────────────────────────────────────────┘
```

Backend: Python (managed with `uv`, pinned to 3.12/3.13 if any dependency lacks 3.14 wheels), FastAPI,
SQLAlchemy + SQLite, APScheduler. The MCP server runs as its own process (streamable HTTP on localhost),
so it can also be plugged into Claude Desktop or other MCP clients later.

Runtime (decided): **native Windows.** Docker is installed here but its daemon isn't running and no
containers use it. The processes are app, MCP server, Tor (Expert Bundle) and Caddy, all run as Windows
services via NSSM / WinSW with a single `ops/` script to install and start them.

Report language (decided): **English**; foreign sources are translated during the Deep read stage.

### 2.1 The research workflow (system-defined, not one plain prompt)
Starts at `send_time − 30 min`. **There is no deadline: depth and breadth win over punctuality.** If research
takes longer, the report is simply delivered when it is finished (the app shows the run as "researching" with
live stage progress). Stages have generous *coverage targets* (countries, languages, outlets, ownership mix) rather than
time limits, plus a safety cap on tool calls so a broken loop cannot run forever.

| # | Stage | What DeepSeek does | Output (JSON-validated) |
|---|---|---|---|
| 0 | **Brief** | Expands the topic: entities, regions involved, multilingual keywords (EN/RU/ZH/KO/AR/ES/FR/DE + local), which countries' views matter. | `ResearchBrief` |
| 1 | **Recall** | `memory_search` over stories already reported in the window (daily = last 24 h, weekly = last 7 days). | known-story fingerprints |
| 2 | **Discover** | Fan-out: GDELT per country/language, registry RSS, web search. Goal: ≥ N countries, ≥ M outlets, mixed ownership types. | candidate articles |
| 3 | **Cluster & triage** | Groups articles into events. Labels each **NEW / UPDATE (with what changed) / ALREADY-COVERED**. Already-covered events are dropped unless there is real new information. | `StoryCluster[]` |
| 4 | **Deep read** | `fetch_article` on the best 2–6 sources per cluster across perspectives (wire → regional → state media), via Tor when needed. Translates while reading. | evidence notes with quotes + URLs |
| 5 | **Verify** | Claim table: confirmed (≥2 independent), single-source, state-media-only, contested (sources contradict). | `Claim[]` |
| 6 | **Perspectives** | Per outlet: stance/framing summary (1–2 sentences), link, country, coordinates → map pins. Per region: overall angle + blindspots. | `Perspective[]` |
| 7 | **Write** | Briefing layer: title, TL;DR, researched text per story, a gist per section item with the day's picks and shifts since the last report, what to watch. | `Digest` |
| 8 | **Proofread** | Story texts, summary and watch list checked against the evidence: citations support the sentences, claims attributed, nothing already covered. Returns only fixes. | final `Digest` |

Every stage's inputs, tool calls and outputs are stored, so each run can be inspected in the UI ("how was this made").

### 2.2 Data model (core)
- `Topic` — title, research instructions, cadence (daily / weekly + weekday), send time, timezone, active, delivery targets.
- `Run` — topic, status, stage timings, token usage/cost, errors.
- `Report` — run, markdown, structured JSON, created_at, pinned, read.
- `Story` — topic, fingerprint, title, first_seen, last_updated, status history (for dedupe and update detection).
- `Outlet` — name, domain, country, city, lat/lng, language, ownership type, reliability tier, feeds, access route.
- `Perspective` — report, outlet, url, summary, stance → **map pins**.
- `Evidence`, `Claim` — kept per run for auditability.

### 2.3 Access control (public IP)
- Public entry is Caddy on 443 (HTTPS, see 2.4); the app binds `127.0.0.1:<port>` behind it.
- On first start (and whenever a code has been used), a random **4-character one-time code** (uppercase, no ambiguous characters) is written to `access-code.txt` in the project root.
- First visit from a browser → code screen. Correct code → long-lived signed, HttpOnly session cookie for that device, and the code is burned (a fresh one is written for the next device).
- Brute-force protection: 5 attempts per IP per 15 min, global lockout after repeated failures. Device sessions can be revoked in Settings.
- The PWA keeps its session cookie after "Add to Home Screen", so the code is entered once per device.

### 2.4 Delivery ("it messages me") — iPhone web push (decided)
The web app is an installable **PWA**. On iPhone (iOS 16.4+) you open it in Safari → Share → *Add to Home Screen*,
open it from the home screen, and allow notifications. The server then sends **Web Push** (VAPID, `pywebpush`)
when a report is ready; tapping the notification opens that report and its map. Every report is also in the app inbox.

Hard requirement from Apple: web push only works for a home-screen PWA served over **HTTPS with a publicly trusted
certificate** (self-signed does not work). Plan:
- **Caddy** reverse proxy in front of the app with automatic Let's Encrypt certificates.
- Hostname: your own domain or a free DuckDNS name if you have one; otherwise `<your-ip-with-dashes>.sslip.io`, which resolves to your public IP with no setup.
- You open ports **80 + 443** on the router and Windows firewall yourself (port 80 is needed for certificate issuance).
- The app itself listens only on localhost behind Caddy.

---

## 3. UI (minimal, Impeccable-driven)
- **Home**: list of topics as quiet cards. Each shows next delivery, cadence, last report. One "+ New topic" action.
- **Topic editor**: what to research (free text), cadence (daily / weekly + day), send time, delivery channel. Plus a "Run now" button.
- **Report view**: editorial reading layout; badges for NEW / UPDATE; claim confidence markers; source list.
- **World map** (per report): pins per outlet, colour by ownership type (public / private / state), clustered when dense. Click → side panel with outlet profile, 1–2 sentence framing summary, links. Region filter ("show only Asia"), "compare two pins".
- **History**: timeline per topic + global search; filters (topic, date range, pinned, unread); pin, delete, export to Markdown; story threads showing how one story evolved across reports.
- **Run inspector**: live stage progress while researching; afterwards the trace and cost.
- **Settings**: DeepSeek key status, notifications (enable on this device, send a test), Tor status (with per-route health), devices/sessions.

---

## 4. Milestones

### M1 — Foundation
Repo + project structure, config (`.env`), SQLite models + migrations, FastAPI app, access-code gate + `access-code.txt`, topics CRUD API, scheduler (runs start at T−30 min, survives restart, catches up missed slots), dev runner scripts.
**Done when:** you can open `http://<ip>:<port>`, unlock with the code, and create/edit topics through the API; scheduled jobs fire a stub run.

### M2 — Intelligence core
Outlet registry (~150 outlets, coordinates, feeds, access routes) + reliability seed data; Tor service management (start, health, NEWNYM, exit-country instance); MCP server with all tools; DeepSeek agent loop (thinking + max effort + tool calls + reasoning passback); 9-stage orchestrator with coverage targets and loop safety caps; dedupe memory; report + perspectives persisted. CLI: `newsmachine run <topic>`.
**Done when:** a real run on a test topic produces a cited report with ≥10 countries' perspectives, including at least one Tor-fetched RU/CN/KP source; a second run the same day reports only new or updated stories.

### M3 — HTTPS + PWA + Web Push
Caddy with automatic Let's Encrypt (domain / DuckDNS / sslip.io), PWA manifest + service worker + icons, VAPID keys, push subscription per device, notification on report ready (title = topic, body = TL;DR, tap → report), retry and delivery log, "send test notification" button.
**Done when:** a scheduled topic arrives as a notification on your iPhone at the set time.

### M4 — Frontend (Impeccable)
Install Impeccable → `PRODUCT.md`/`DESIGN.md`; build home, topic editor, report reader, world map, history, run inspector, settings; `critique` + `audit` + `polish` passes; mobile layout.
**Done when:** every screen passes an Impeccable critique and works on phone width.

### M5 — Hardening & ops
Tests (unit for tools/dedupe/auth; recorded-fixture tests for the agent pipeline), quality evals on 3 fixed topics, cost tracking, log rotation, backups of the SQLite file, all processes as Windows services with auto-restart, README.
**Done when:** it survives a reboot unattended and has run daily for several days without manual fixes.

---

## 5. Repository layout (planned)
```
NewsMachine/
  PLAN.md  PRODUCT.md  DESIGN.md  README.md  .env.example  access-code.txt (generated, git-ignored)
  backend/
    newsmachine/
      api/          # FastAPI routers (auth, topics, reports, map, history, runs, settings)
      core/         # config, db, security, scheduler
      research/     # orchestrator, stages, prompts, schemas, deepseek client
      mcp_server/   # MCP tools (gdelt, feeds, fetch, tor, memory, notebook)
      sources/      # outlet registry (YAML) + reliability data
      delivery/     # telegram, email
    tests/
  frontend/         # React + Vite + TS + MapLibre
  ops/              # tor config, service install scripts, caddy
```

## 6. Risks & mitigations
| Risk | Mitigation |
|---|---|
| A maximum-depth run takes longer than 30 min | Accepted by design: delivered when done. Parallel fetches keep it reasonable; lead time configurable (`NM_LEAD_MINUTES`). |
| State sites block Tor exits too | Multiple routes, mirrors (e.g. KCNA Watch-style archives), GDELT snippets as fallback evidence. |
| Hallucinated facts or sources | Claims must reference fetched evidence ids; QA stage rejects uncited claims; URLs are validated. |
| Duplicate stories across days | Story fingerprints + LLM triage against memory; updates show an explicit "what changed". |
| Public exposure | One-time codes, rate limiting, HttpOnly cookies, no secrets in the frontend, optional HTTPS. |
| DeepSeek API changes model ids | Model id + effort live in `.env`; a startup check calls `/models`. |
