<h1 align="center">NewsMachine</h1>

<p align="center">
  <em>A self-hosted news station that researches your topics across the world's press and delivers scheduled briefings.</em>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.11%2B-3776ab?style=flat-square&labelColor=0a0a0a&logo=python&logoColor=white">
  <img src="https://img.shields.io/badge/frontend-react-20232a?style=flat-square&labelColor=0a0a0a&logo=react&logoColor=white">
  <img src="https://img.shields.io/badge/research-deepseek-4d6bfe?style=flat-square&labelColor=0a0a0a">
  <img src="https://img.shields.io/badge/hosting-self%20hosted-8a8a8a?style=flat-square&labelColor=0a0a0a">
</p>

---

A self-hosted world news station powered by DeepSeek. Add topics; on schedule it researches each
topic across the world's press and sends you a briefing, with a map of how different countries
cover it. See [PLAN.md](PLAN.md) for the full design and milestones.

**Status:** milestone 4 (the app). Topics are researched on schedule by DeepSeek through the
NewsMachine MCP server, across ~150 curated outlets (state media via Tor) plus worldwide news search.
Each report opens on a summary of all the news, then the stories with what every outlet said, grouped by
region, and a world map of the outlets. You get a notification on your phone when it's ready.

The app is designed with [Impeccable](https://github.com/pbakaus/impeccable) (installed in `.claude/`):
[PRODUCT.md](PRODUCT.md) holds the product brief, [DESIGN.md](DESIGN.md) the visual system ("Foreign Press
Review": newsprint, Caslon, press-red folios, outlet names set like small mastheads).

## Setup (Windows)

```powershell
.\scripts\setup.ps1      # venv, dependencies, .env, database, web app build (needs Node.js)
.\scripts\dev.ps1        # start on http://<this machine>:8740 (auto-reload)
.\scripts\test.ps1       # run tests
```

Working on the web app: `cd frontend; npm run dev` serves it with hot reload on http://localhost:5173 and
forwards `/api` to the server on 8740. `npm run build` writes the production files into
`backend/newsmachine/web/app`, which the server serves.

## Running it unattended

```powershell
powershell -ExecutionPolicy Bypass -File scripts\service.ps1 install   # asks for administrator rights once
```

This registers a "NewsMachine" scheduled task that starts the server at boot (as you, without needing you to log
in, no password stored) and keeps it alive: `scripts\supervise.ps1` restarts the server within seconds if it stops,
and the task itself is re-checked every 5 minutes. Tor processes are tied to the server, so they never outlive it.
`scripts\service.ps1 status | restart | uninstall` manage it; `restart` waits for a running research run to finish.

What keeps a run safe:
- **Resuming:** every finished stage (and each story's reading) is checkpointed. A run interrupted by a restart or
  crash continues from where it stopped instead of starting over, and its cost keeps adding up correctly.
- **Backups:** the database is copied to `data\backups\` once a day and again after every new report (the last
  14 days are kept; `newsmachine backup` makes one now). Before any database update a full copy is set aside
  (`newsmachine-before-<version>-<time>.db`), and updates run so that rebuilding a table can't delete the rows
  that hang off it. Restore by stopping the service and copying a backup over
  `data\newsmachine.db`.
- **Housekeeping:** raw material from runs older than 30 days (candidate headlines, full article text) is
  pruned; reports, their sources, maps and story memory are kept for good.
- **Logs:** `data\logs\newsmachine.log` (rotated, 5 x 5 MB) and `data\logs\supervisor.log` (restarts).
- **Quality:** every report gets automatic depth checks (countries, outlets, regions, media mix, state-media
  share, sources per story, checked claims, citations, summary length), shown at the end of the report and with
  `newsmachine quality`. Spending per week and month is under Settings.

On first visit the app asks for a 4-character code. It is in `access-code.txt` in this folder.
Each code unlocks one device and is then replaced with a new one. You can also print it with
`.venv\Scripts\newsmachine code`.

## Guests

Every topic has its own guest link: `/guest/<token>`, shown on that topic's page. Anyone who opens it reads that
topic without a code: its reports, maps and archive, in Latvian or English. Opening another topic's link adds that
topic and nothing else; a guest never sees topic instructions, costs, runs, devices or a topic whose link they did
not open, and can't change anything (the server refuses it, not just the interface). Each link has its own
**rotate** (a new address; the guests who came in through the old one lose that topic and need the new link) and
**revoke** (signs that topic's guests out). Guests are also listed under *Settings → Devices*, where one can be
signed out on its own. A guest can switch push notifications on for each topic they can read, per device; nothing
is sent for a topic whose link they never opened.

## Sharing a story or summary

On the owner's device every story and the briefing summary has a **Share** button. It makes a fixed public address,
`/share/<token>`, that anyone can open without a code - even when the topic is not shared with guests. The page is a
minimal, read-only clipping: for a story, its text with the checked claims (each linking to the outlet that printed
it) and the takes; for the summary, the briefing summary with its story list. It reads in Latvian when the report's
Latvian translation is finished and the reader's browser asks for Latvian, and in English otherwise. Links carry
Open Graph metadata, so a chat shows the headline and summary as a preview. A share never expires, has no separate
switch, and is revoked only by deleting the report it came from. Guests don't get the button: only the owner decides
what becomes public.

## HTTPS and phone notifications

Phones only deliver web notifications over HTTPS with a real certificate (iPhones only to a home-screen app).
This server already runs a Caddy (the RawBoard HTTPS proxy) on ports 80/443, so NewsMachine is added to
it as one more site. From an **elevated** PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\https.ps1
```

It adds `news.<your-ip-with-dashes>.sslip.io` (resolves to your public IP, no DNS setup; use
`-Hostname` for your own domain), backs up and validates the Caddyfile, reloads Caddy, which then gets
a Let's Encrypt certificate, and sets `NM_PUBLIC_URL` in `.env`. Restart NewsMachine afterwards.
On a machine without a Caddy, `-StandaloneCaddyfile` writes `ops\caddy\Caddyfile` for a new one.

Then on the phone, open the HTTPS address, enter the access code, and follow the **setup guide** (the
front page offers it on a phone; also under *Settings*). It shows the steps for that phone:

- **iPhone** (Safari, iOS 16.4 or later): Share → Add to Home Screen, then open NewsMachine from the home
  screen and turn on notifications there. The home-screen app keeps its own cookies, so the guide gives it a
  one-time sign-in link (valid 30 minutes) as its start address: it signs itself in on first launch, no
  second code. If the link has expired it asks for a code, which the guide shows.
- **Android** (Chrome): an **Install NewsMachine** button (or ⋮ → Install app), and notifications can be
  turned on right away, in the browser or the installed app. Notifications show the globe as the status-bar
  icon.
- **A computer**: the guide shows the address and code to open on the phone.

Reports finished before the send time are held and delivered at the send time; a run that fails sends
a short failure notice. The notification log under *Settings* shows what was delivered to which device.
Failed deliveries are retried after 1, 5, 15 and 60 minutes; devices that removed the app are dropped.

## Latvian

The app is in Latvian by default: the whole app, its notifications, and the reports. *Settings → Language →
English* switches a device to English. The interface is translated by hand (`frontend/src/lib/lv.ts`). Reports are translated by DeepSeek
(thinking off, batches in parallel, citation markers checked): a new report is translated as soon as it is
written if any signed-in device reads Latvian, and its notification waits for the translation (up to 20
minutes) so the tap opens it in Latvian. Older reports are translated the first time they are opened in
Latvian; the page fills in as the translation arrives. Each translation is kept, costs roughly $0.05–0.15
per report, and counts in the spending under *Settings*. Source lists and outlets' own headlines stay as
published, and topic names stay as you wrote them.

## How a report is made

Research starts 30 minutes before the send time and runs until it is done (no deadline). A topic set to **By hand**
never runs on its own: press *Research now* on its page and it researches the latest day's news.

1. **Brief**: DeepSeek turns your instructions into a plan: countries whose media matter, multilingual queries, outlets.
2. **Recall**: stories already reported for this topic (daily: last 7 days, weekly: last 21) are loaded.
3. **Discover**: news search in each country's market and language, GDELT, the outlets' feeds, web search. The
   model then widens the net until it has 15+ countries and 40+ outlets.
4. **Cluster**: articles are grouped into stories, each marked new, update, or already covered (covered ones are skipped).
5. **Deep read**: for each story, 8+ outlets from 4+ countries are actually read, including the state media of the
   governments involved (KCNA, Rodong Sinmun, TASS, Xinhua, …) fetched over Tor when needed.
6. **Verify**: claims are labelled confirmed, single source, state media only, contested, or unverified.
7. **Perspectives**: how each region frames it, blindspots, consensus and fault lines.
8. **Write** and 9. **Proofread**: the briefing is written on top of the research: headline and summary, the
   researched text of each story (cited), a one-line gist for every regional view, fault line and blindspot with the
   few worth reading that day picked out (and what shifted since the last report), and what to watch. A second pass
   checks it against the evidence. There is no separate long written report: the page shows the research itself,
   and the Markdown export is put together from the same parts.

Every stage's tool calls are recorded (`/api/runs/<id>/events`).

## Command line

```powershell
.venv\Scripts\newsmachine run 1            # research topic 1 now, in the foreground
.venv\Scripts\newsmachine sources check    # test every outlet feed (direct and via Tor)
.venv\Scripts\newsmachine mcp --topic 1    # serve the research tools to another MCP client over stdio
.venv\Scripts\newsmachine backup           # back up the database now and prune old raw material
.venv\Scripts\newsmachine quality          # depth checks for the 10 most recent reports
.venv\Scripts\newsmachine digest 1         # add story texts and highlights to report 1 (made before 0.7)
```

## Sources and their limits

- **Outlet registry**: `backend/newsmachine/sources/outlets.yaml` lists ~150 outlets with location, ownership,
  reliability, feeds and access route. Edit it freely, then run `sources check`.
- **News search** (Bing News RSS by country market) and **DeepSeek web search** are the discovery workhorses.
- **GDELT** is used when it answers, but it rate-limits hard; after repeated refusals it is skipped for 15 minutes.
- **Tor** (`ops/tor`, started automatically) reaches KCNA, Rodong Sinmun, Voice of Korea, TASS, RIA, Iranian outlets and
  others. RT and Izvestia use certificates from Russia's national CA, which normal trust stores reject, so they are
  covered through search results and other outlets rather than read directly.

## Configuration

All settings live in `.env` (see `.env.example`). The important ones:

| Variable | Default | Meaning |
|---|---|---|
| `NM_PORT` | `8740` | Web port |
| `NM_PUBLIC_URL` | — | Public HTTPS address, set by `scripts\https.ps1` |
| `NM_TRANSLATE_CONCURRENCY` | `10` | Parallel DeepSeek requests when translating a report into Latvian |
| `NM_BACKUP_KEEP` | `14` | Daily database backups kept |
| `NM_RETAIN_RAW_DAYS` | `30` | Days to keep candidate headlines and article text after a run |
| `NM_LEAD_MINUTES` | `30` | Research starts this long before a topic's send time. Runs are never cut short. |
| `NM_CATCHUP_HOURS` | `6` | A slot missed while the server was off still runs if at most this late |
| `NM_TIMEZONE` | this machine's | Default timezone for new topics |
| `DEEPSEEK_API_KEY` | — | Required for research |
| `DEEPSEEK_MODEL` / `DEEPSEEK_REASONING_EFFORT` | `deepseek-flash` / `max` | Model and reasoning effort |
| `NM_TARGET_COUNTRIES` / `NM_TARGET_OUTLETS` | `15` / `40` | Breadth discovery must reach |
| `NM_MAX_STORIES` / `NM_SOURCES_PER_STORY` | `8` / `8` | Depth per report |

## API

Interactive API docs are at `/api/docs` once you've unlocked the device.
