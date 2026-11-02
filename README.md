# NewsMachine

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

Keep the server running for scheduled research: a run takes 30 to 60 minutes and starts over if the server
stops in the middle.

On first visit the app asks for a 4-character code. It is in `access-code.txt` in this folder.
Each code unlocks one device and is then replaced with a new one. You can also print it with
`.venv\Scripts\newsmachine code`.

## HTTPS and iPhone notifications

iPhones only deliver web notifications to a home-screen app served over HTTPS with a real certificate.
This server already runs a Caddy (the RawBoard HTTPS proxy) on ports 80/443, so NewsMachine is added to
it as one more site. From an **elevated** PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\https.ps1
```

It adds `news.<your-ip-with-dashes>.sslip.io` (resolves to your public IP, no DNS setup; use
`-Hostname` for your own domain), backs up and validates the Caddyfile, reloads Caddy, which then gets
a Let's Encrypt certificate, and sets `NM_PUBLIC_URL` in `.env`. Restart NewsMachine afterwards.
On a machine without a Caddy, `-StandaloneCaddyfile` writes `ops\caddy\Caddyfile` for a new one.

Then on the iPhone (iOS 16.4 or later):

1. Open the HTTPS address in **Safari** and enter the access code.
2. Tap **Share**, then **Add to Home Screen**.
3. Open NewsMachine **from the home screen**. If it asks for a code again (the home-screen app keeps
   its own sign-in), use the one under *Notifications, Add another device* in Safari.
4. Tap **Turn on notifications** and allow them, then **Send a test notification**.

Reports finished before the send time are held and delivered at the send time; a run that fails sends
a short failure notice. The *Recent notifications* list shows what was delivered to which device.
Failed deliveries are retried after 1, 5, 15 and 60 minutes; devices that removed the app are dropped.

## How a report is made

Research starts 30 minutes before the send time and runs until it is done (no deadline):

1. **Brief**: DeepSeek turns your instructions into a plan: countries whose media matter, multilingual queries, outlets.
2. **Recall**: stories already reported for this topic (daily: last 7 days, weekly: last 21) are loaded.
3. **Discover**: news search in each country's market and language, GDELT, the outlets' feeds, web search. The
   model then widens the net until it has 15+ countries and 40+ outlets.
4. **Cluster**: articles are grouped into stories, each marked new, update, or already covered (covered ones are skipped).
5. **Deep read**: for each story, 8+ outlets from 4+ countries are actually read, including the state media of the
   governments involved (KCNA, Rodong Sinmun, TASS, Xinhua, …) fetched over Tor when needed.
6. **Verify**: claims are labelled confirmed, single source, state media only, contested, or unverified.
7. **Perspectives**: how each region frames it, blindspots, consensus and fault lines.
8. **Write** and 9. **QA**: the briefing is written with citations, checked, and saved with its sources and map pins.

Every stage's tool calls are recorded (`/api/runs/<id>/events`).

## Command line

```powershell
.venv\Scripts\newsmachine run 1            # research topic 1 now, in the foreground
.venv\Scripts\newsmachine sources check    # test every outlet feed (direct and via Tor)
.venv\Scripts\newsmachine mcp --topic 1    # serve the research tools to another MCP client over stdio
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
| `NM_LEAD_MINUTES` | `30` | Research starts this long before a topic's send time. Runs are never cut short. |
| `NM_CATCHUP_HOURS` | `6` | A slot missed while the server was off still runs if at most this late |
| `NM_TIMEZONE` | this machine's | Default timezone for new topics |
| `DEEPSEEK_API_KEY` | — | Required for research |
| `DEEPSEEK_MODEL` / `DEEPSEEK_REASONING_EFFORT` | `deepseek-flash` / `max` | Model and reasoning effort |
| `NM_TARGET_COUNTRIES` / `NM_TARGET_OUTLETS` | `15` / `40` | Breadth discovery must reach |
| `NM_MAX_STORIES` / `NM_SOURCES_PER_STORY` | `8` / `8` | Depth per report |

## API

Interactive API docs are at `/api/docs` once you've unlocked the device.
