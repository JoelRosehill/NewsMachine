# NewsMachine

A self-hosted world news station powered by DeepSeek. Add topics; on schedule it researches each
topic across the world's press and sends you a briefing, with a map of how different countries
cover it. See [PLAN.md](PLAN.md) for the full design and milestones.

**Status:** milestone 1 (foundation) — web app, access codes, topics, scheduler. Research runs are a stub until milestone 2.

## Setup (Windows)

```powershell
.\scripts\setup.ps1      # venv, dependencies, .env, database
.\scripts\dev.ps1        # start on http://<this machine>:8740 (auto-reload)
.\scripts\test.ps1       # run tests
```

On first visit the app asks for a 4-character code. It is in `access-code.txt` in this folder.
Each code unlocks one device and is then replaced with a new one. You can also print it with
`.venv\Scripts\newsmachine code`.

To reach the app from outside your network, allow TCP port 8740 (or `NM_PORT`) through Windows
Firewall and your router. Milestone 3 puts HTTPS (Caddy) in front, which iPhone notifications need.

## Configuration

All settings live in `.env` (see `.env.example`). The important ones:

| Variable | Default | Meaning |
|---|---|---|
| `NM_PORT` | `8740` | Web port |
| `NM_LEAD_MINUTES` | `30` | Research starts this long before a topic's send time. Runs are never cut short. |
| `NM_CATCHUP_HOURS` | `6` | A slot missed while the server was off still runs if at most this late |
| `NM_TIMEZONE` | this machine's | Default timezone for new topics |
| `DEEPSEEK_API_KEY` | — | Needed from milestone 2 |

## API

Interactive API docs are at `/api/docs` once you've unlocked the device.
