# AI Stock Intelligence (India)

A self-hosted research analyst and portfolio monitor for NSE/BSE-listed companies, running on a local LLM.

- **Research:** name a company, a sector, a set of competitors or your own portfolio, pick the parameters and history
  (3, 5 or 10 years), and get a sectioned report in the browser plus a PDF, a PowerPoint deck and an Excel workbook.
- **Monitoring:** holdings and watchlist are checked on a daily schedule for exchange filings, news, price and volume
  signals, shareholding changes and upcoming events. News is grouped into events and classified by severity
  (Critical / Important / Informational) and verification (filing / media report / unconfirmed). An evening brief
  explains what changed and why it matters.

Everything is free-data and single-user (no login), meant to run on your own machine or LAN.

> For research and information only. Not investment advice. The app makes no buy or sell recommendations.

## How it works

**Python computes every number, and the LLM only interprets.** Statements, ratios, CAGR, valuation multiples,
indicators, peer ranks and scenarios are calculated deterministically and put into a fact sheet. Each agent (planner,
company, sector, fundamental, technical, news, risk, report writer, daily intelligence) receives only the facts it
needs and must answer in a fixed JSON schema.

Every paragraph carries a label:
- *Verified fact*
- *Reported*
- *AI interpretation*
- *Background (unverified)*

A validator then checks every figure in the AI's text against the computed data and flags any figure it cannot match.
Each report ends with appendices covering sources, data dates, assumptions and methodology. Every LLM call is logged
with its input and output on the **AI Agents** page.

| Service | Role |
|---|---|
| `web` (Next.js, port 3000) | The UI. It proxies `/api` to the API. |
| `api` (FastAPI, port 8000) | REST API. On start it runs migrations and loads the symbol and sector lists. |
| `worker` | Data fetching, analytics and document rendering (Celery queues `data` and `render`) |
| `worker-llm` | All LLM calls, one at a time (queue `llm`), because Ollama serves one request at a time |
| `beat` | A one-minute tick that starts monitoring stages when they are due |
| `db` | PostgreSQL 16 with pgvector, for data and news embeddings |
| `redis` | Celery broker and cache |

## Requirements

- Docker with Compose
- An Ollama server reachable from the containers, with:
  - `gpt-oss:20b` for writing and classification
  - `bge-m3` for news embeddings (`ollama pull bge-m3`)

  Other models can be chosen on the Settings page.
- Internet access for the free data sources

## Start

```bash
cp .env.example .env        # set OLLAMA_URL if your Ollama is elsewhere
docker compose up -d --build
```

Open http://localhost:3000. The sidebar shows the status of the database, the LLM and the cache. The first start takes
about a minute while the NSE symbol master (~2,600 companies) and the Nifty sector lists load.

Host ports:
- 3000: web
- 8010: API, with interactive docs at http://localhost:8010/docs
- 5433: Postgres
- 6380: Redis

Postgres and Redis use non-default ports so they don't clash with local installations.

## Using it

1. **AI Research.** Either type a request and choose *Plan with AI*, or fill in the builder:
   - research type
   - companies or sector
   - history
   - parameter groups
   - outputs

   A company deep dive takes about 3–5 minutes on `gpt-oss:20b`; a sector report takes longer. Progress shows live.
   Builder setups can be saved as templates.
2. **Reports & Presentations.** Read the report in the browser, see the figures the validator flagged, and download
   the PDF, PPTX or XLSX. Use *Printable* for the HTML version.
3. **Fundamental & Technical.** For any stock: an interactive chart (candles with SMA 20/50/200, volume, RSI, MACD
   and optional Bollinger bands), financial tables, ratios, technical levels, peers, news and filings. Sector pages
   list their constituents.
4. **Portfolio and Watchlist.** Add holdings or import a CSV. Zerodha Console exports work, as does any file with
   `symbol,quantity,avg_price` columns (see `samples/holdings_sample.csv`).
5. **Automation & Schedule.** All times are IST. Market stages run on weekdays; news runs every day:

   | Stage | Default timing |
   |---|---|
   | Pre-market | 08:30 |
   | Market hours | every 15 min, 09:15–15:30 |
   | News | every 60 min, 07:00–22:00 |
   | Post-market | 16:15 |
   | Evening brief | 19:00 |

   Change the times, switch stages on or off, or use *Run now*.
6. **News Intelligence.** Browse event clusters with filters, exchange filings, and alerts. Edit alert rules and
   thresholds under **Settings**, where you can also create custom sectors (for example Defence) and test the LLM
   connection.

## Data sources (free)

| Data | Source |
|---|---|
| Symbols | NSE `EQUITY_L.csv` |
| Sectors | Nifty sector index constituent files (niftyindices.com) |
| Prices, statements, profiles | Yahoo Finance (`.NS`), end-of-day and adjusted |
| Filings, results, board meetings, corporate actions, insider trades, shareholding | NSE public RSS feeds |
| News | Google News RSS (India edition), Economic Times, Livemint, Moneycontrol |
| Regulators | SEBI and RBI press releases |

### Limitations

- **Fundamentals cover about 4 fiscal years.** That is all Yahoo provides for Indian companies. Reports state the
  actual coverage. Banking-specific metrics such as NIM and GNPA are not in the free data.
- **Prices are end-of-day or delayed.** Intraday checks use delayed 15-minute bars.
- **Filings history starts when you install the app.** The NSE RSS feeds hold recent items only.
- **USD reporters are converted.** Companies that report in USD, such as Infosys, are converted to INR: income and
  cash-flow items at the period-average exchange rate, balance sheets at the period-end rate. The P/E and P/B are
  cross-checked against Yahoo's, and large differences are flagged.

## Deploying to WorkflowHub

The app uploads to WorkflowHub as an **application** (a `node.yaml` with no `path`, plus a docker-compose file). Build the upload zip:

```bash
.venv/Scripts/python scripts/make_workflowhub_zip.py   # -> dist/ai-financial-research-workflowhub.zip
```

The zip has `node.yaml` and `docker-compose.yml` at its root, taken from `deploy/workflowhub/`, plus `backend/`, `frontend/`, `samples/` and this README. Before writing the zip, the script checks the platform's rules:

- the 10,000-file and 500 MB limits
- a Dockerfile in every `build:` folder
- container-only ports
- no folder mounts and no `env_file`
- no `.env` in the zip

The platform compose file differs from the local one in five ways:

- `AUTH_MODE: platform` turns on WorkflowHub sign-in.
- Only `web` publishes a port, and only the container port (3000).
- Every service spells out its own `environment`, with no YAML anchors. Only the LLM API key comes from `.env`.
- Data is in named volumes.
- The API starts serving right after migrations and runs the first-run bootstrap in the background, so the platform's 30-second start-up check passes.

**Sign-in on WorkflowHub** (`backend/app/platform_auth.py`, `frontend/lib/platformAuth.ts`):

- `GET /api/auth/platform-config` returns `{"sso_enabled": true}`, so the platform puts its sign-in gate in front of the app.
- The page sends the platform token to `POST /api/auth/platform-session`. The backend verifies it with the platform's auth service (`WFH_AUTH_SERVICE_URL`/tokens/details). On success it stores the session in an HttpOnly cookie, so downloads and chart images are authenticated too.
- Every `/api` route except `/api/auth/*` requires a verified user. A refused token gets 401 and an unreachable auth service gets 503; neither ever opens a session.
- When the app is opened outside the gate, it shows a form that signs in with the platform email and password.
- **The app is single-user.** The first platform user to sign in through the browser becomes its owner, and only that person gets in, in the browser or through an agent. The owner is recorded by email and by platform user id. An optional `ALLOWED_EMAILS` environment value (comma-separated) on the backend services replaces this with a fixed list. Everyone on the list shares the same portfolio and watchlist.

**Agent access (shared API).** `node.yaml` declares 15 endpoints under `api:` (base path `/api`) for other apps and AI agents:

- reads: company search, stock analysis and peers, market overview, portfolio, watchlist, the latest daily brief, news, alerts, research job status, and reports
- writes: add to watchlist, plan research, start a research job

Nothing that deletes data or changes settings is shared. To turn it on after uploading, open the app → Sharing → Agent access (MCP) → Expose to agents.

WorkflowHub forwards each call with a signed `X-Wfh-User` header naming the person asking. The backend checks it:

- it is a JWT (HS256) signed with `WFH_APP_API_SECRET`, with audience `WFH_APP_API_AUDIENCE` and issuer `workflowhub`; WorkflowHub injects both values at start
- a bad signature, audience, issuer or expiry gets 401, and the request never falls back to another credential
- a valid person who is not the owner gets 403

From a script, call an endpoint with the owner's platform token: `curl https://<app>.instavivai.com/api/portfolio -H "X-Auth-Token: <platform token>"`.

The local `docker compose up` leaves `AUTH_MODE` unset, so it runs without a login.

**AI model.** The upload uses the INSTAVIV LLM API (`https://llm.instavivai.com/v1`, model `gpt-oss:20b`), not Ollama:

- The API key goes in `deploy/workflowhub/.env` as `LLM_API_KEY=...` before you build the zip. Git ignores the file, the zip carries it at its root, and WorkflowHub leaves it out when the app's code is downloaded. Anyone with the zip can read the key, so do not share the zip.
- Or leave it empty and enter the key in the app under Settings → AI model (**Test connection**, then **Save**). A key saved there is kept in the app's database, is never sent back to the browser, and replaces the one from `.env`. With no key at all, research jobs fail with "No LLM API key is set".
- **Two models are used.** The API gives `gpt-oss:20b` only about 4,096 tokens for prompt, thinking and answer together (measured 17 Dec 2026) and silently drops part of a longer prompt. So short prompts go to `gpt-oss:20b`, and longer ones, or ones it fails to answer, go to the API's `auto` model (`qwen3.5:9b` when measured). The AI Agents page shows which model answered each call. If the server's window is raised, raise **Context window** in Settings to match, and `gpt-oss:20b` handles more.
- The API replaces the caller's system message with its own, so for this provider the app sends its instructions inside the user message.
- Answers are limited to 2,048 tokens. When one is cut off, the app asks again for a shorter one.
- On "too many requests" or "model busy" the app waits and tries again. With a bad key or no credits, the research job stops and shows the reason.
- If the API's safety check blocks a news story, only that story is left unclassified.
- The text sent to the API includes the facts for a report and, for the daily brief, portfolio totals and holdings.

To upload: open WorkflowHub's upload page, choose the zip and watch the build log. The first start takes about a minute. Then open the app right away, so that you become its owner, and press Settings → AI model → Test connection. Uploading again with the same `key` creates a new version.

## Development

The backend needs Python 3.12. Run from `backend/` against the compose database and Redis:

```bash
python -m venv .venv && .venv/Scripts/pip install -r backend/requirements.txt   # Windows path
cd backend
export DATABASE_URL=postgresql+psycopg://asi:asi@localhost:5433/asi REDIS_URL=redis://localhost:6380/0 DATA_DIR=../data
alembic upgrade head && python -m app.bootstrap
uvicorn app.main:app --reload
celery -A app.worker.celery_app worker -Q data,render,llm -c 2 --pool=solo   # --pool=solo on Windows
pytest
```

The frontend needs Node 20 or later:

```bash
cd frontend && npm install && npm run dev   # proxies /api to http://localhost:8000
```

PDF rendering uses WeasyPrint, which needs Pango. It works in the Docker image; on Windows, use Docker for PDFs.

### Browser smoke test

`e2e/ui_smoke.py` drives the running app at http://localhost:3000 with Playwright and the installed Microsoft Edge (no browser download). It covers:

- every sidebar page
- stock search and the price chart
- adding and removing a watchlist item
- the news tabs
- the report viewer and its PDF/PPTX/XLSX downloads
- the AI research planner, which plans only and never starts a run
- the LLM connection test
- the phone-width menu and horizontal overflow

It prints PASS/FAIL per check and saves screenshots to `e2e/ui/`.

```bash
.venv/Scripts/pip install playwright
.venv/Scripts/python e2e/ui_smoke.py
```

## Project layout

```
backend/app/
  api/          REST routes
  providers/    market (yfinance), exchange (NSE RSS), news, symbols, cache, http
  analytics/    fundamentals, technicals, peers, scenario, portfolio, metrics catalog
  research/     spec, fact sheet, sections, tables, validator, pipeline
  agents/       planner, news classifier, section writers (prompt + schema each)
  llm/          Ollama client (JSON-schema output, retries, run logging)
  outputs/      charts (matplotlib), PDF (WeasyPrint), PPTX, XLSX
  monitoring/   schedule, signals, news pipeline, alerts, stages, daily brief
  worker/       Celery app and tasks
frontend/       Next.js app (one page per navigation item)
```
