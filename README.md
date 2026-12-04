# AuctionForge

AuctionForge is an IPL scouting and auction planning workspace. It turns a
natural-language brief into a ranked shortlist, checks franchise constraints,
proposes bid ceilings, and exports a board summary and player dossiers.
Humans approve the shortlist, bids, and any email outreach. The same app
includes a searchable IPL Handbook and cited Q&A covering the 2022–2026 seasons
and selected 2026/27 auction material.

## Quick start

From the repository root, with Docker and Docker Compose installed:

```sh
LLM_PROVIDER=fake docker compose up --build -d --wait
```

Open [AuctionForge](http://localhost:5173). The offline demo signs in as
`offline-demo` with approver access. It uses a deterministic brief parser,
real historical deliveries, and a labelled sample auction pool and franchise
state. Q&A extracts cited passages from the handbook. The application needs
no model, search, or email credentials. The first build may need network
access to pull images and dependencies.

1. In **War room**, select a franchise and enter “Find an Indian seamer for
   the death overs under Rs 4 Cr.”
2. Click **Run Scouting**. Inspect the agent activity feed, shortlist, and
   citations. Approve or edit the shortlist, then review the bid ceilings.
3. Choose **Skip email** in offline mode. Open the completed dossier or
   return to the run from **Run history**.
4. In **Handbook**, pick a season, team, player, or venue. In **IPL Q&A**,
   ask “Who won IPL in 2022?” and open the cited PDF passage.
5. Try “Most consistent death-overs seamer across the last 3 seasons” to see
   season-level evidence and minimum sample sizes in the shortlist.

| Service | Local address | Purpose |
| --- | --- | --- |
| Frontend | [localhost:5173](http://localhost:5173) | React workspace and same-origin API proxy |
| API | [localhost:8000/docs](http://localhost:8000/docs) | FastAPI and OpenAPI. Live mode requires a session to open the docs. |
| PostgreSQL | `localhost:5433` | LangGraph checkpoints in Compose |
| Qdrant | [localhost:6335/dashboard](http://localhost:6335/dashboard) | Search collections and citation payloads |

Override host ports with `API_PORT`, `UI_PORT`, or `QDRANT_PORT` if needed.
Stop the services with `docker compose down`. Named volumes retain state.

## Architecture

```mermaid
flowchart TD
    UI["React, Vite and Recharts"] <-->|HTTP and SSE| API["FastAPI"]
    API --> Graph["LangGraph supervisor and specialist nodes"]
    Graph --> Stats["SQLite scouting stats and auction pool"]
    Graph --> Franchise["Franchise purse, squad and limits"]
    Graph --> Provider["OpenAI, Anthropic or deterministic parser"]
    Graph --> Gates["Shortlist, bid and outreach interrupts"]
    Gates --> Checkpoint["Postgres in Compose or SQLite locally"]
    Gates --> Email["Approved email through SMTP"]
    Graph --> Reports["Markdown and PDF dossiers"]
    API --> History["SQLite historical IPL database"]
    Cricsheet["Cricsheet IPL archive and attributed IPL supplements"] --> History
    History --> PDF["Generated handbook PDF"]
    PDF --> Hybrid["PDF chunks, BM25 and vector search"]
    Hybrid --> Qdrant["Qdrant with local vector fallback"]
    Hybrid --> API
    History --> Graph
```

### What happens when you click Run Scouting

| Step | What the application does |
| --- | --- |
| Start | FastAPI validates the brief and franchise, creates a run ID, and starts the graph in a background task. The React client follows `GET /runs/{id}/events` over SSE. |
| Brief | The Brief agent extracts the role, phase, budget, and constraints. If required fields are missing, the graph pauses for clarification. Historical briefs without a cap can use the franchise purse. |
| Discovery and analysis | Discovery filters the configured player pool. The Analyst ranks qualified candidates using phase metrics and attaches stat query IDs or retrieved evidence. It can use multi-season rates and venue or opposition splits when samples qualify. |
| Shortlist gate | The graph calls `interrupt()`. A user with approval rights can approve, edit, or reject the shortlist. |
| Budget and bidding | The agents check remaining purse, squad capacity, overseas slots, and role balance context. A proposed ceiling is capped at the lowest of the purse, the brief cap, and twice the listed base price. Verified past sale prices and subsequent performance appear as context where available. |
| Bid and outreach gates | Approvers can reduce or remove bids and review draft emails. To send an email, they approve a draft and supply its recipient. Choosing **Skip email** continues to reporting. |
| Reporting | The Report agent produces the board summary and player dossiers. The completed run exposes the state, events, usage, and report downloads. |

LangGraph uses the run ID as its checkpoint thread ID. FastAPI requires the
current interrupt ID on resume, so an approval for an earlier gate is rejected.
Approval-gate state survives an API restart with the backing volume intact.
The API runs jobs in-process. A process stop during active work can leave a run
failed, so restart recovery is verified at persisted approval gates.

### Design decisions

| Decision | Reason and trade-off |
| --- | --- |
| LangGraph for orchestration | Typed state makes each agent’s inputs and outputs inspectable. Checkpoints and interrupts let a human make a decision across process restarts. FastAPI owns transport, sessions, and request handling. |
| SQL for cricket metrics | Aggregation rules are explicit and reproducible. A shortlist metric can be traced to a stored row and its sample. Named venues and opponents only contribute scoped evidence when minimum samples are met. |
| Separate historical and live auction datasets | Historical results can be rebuilt independently of the eligible auction pool and purse snapshot. Cricsheet registry IDs join a player’s records across seasons. |
| Qdrant for vector search | Dedicated collections persist document vectors and source payloads. BM25 and local hashed vectors keep retrieval usable when Qdrant is unavailable. |
| Hybrid retrieval and PDF citations | BM25 is useful for names, years, and exact terms. Vector search adds candidates. Reciprocal-rank fusion and query-term reranking order the passages. The PDF is both the published reference and the Q&A corpus. |
| Deterministic budget checks | The model interprets the request. Explicit rules enforce budget and lineup constraints, so a model response cannot raise a configured ceiling. The ceiling is a heuristic for review. |
| Human approval before email | Email is an external side effect. The operator supplies the recipient, and the SMTP tool records attempts per run and draft to avoid automatically repeating an uncertain send. |

### Where state lives

| Store | Contents |
| --- | --- |
| PostgreSQL, Compose | LangGraph checkpoint state. Compose supplies `DATABASE_URL` and uses the `postgres-data` volume. The local database, user and password are `auctionforge`, `auctionforge`, and `auctionforge_local`. |
| SQLite, application data | Auction stats, run registry, local checkpoints when PostgreSQL is unconfigured, user sessions, email attempt records, and the historical `handbook.sqlite` database. Compose mounts the `app-data` volume at `/app/var`. Local development uses `var/` by default. |
| Qdrant | `ipl_handbook_lexical` stores hashed text vectors. `ipl_handbook_semantic` is populated when OpenAI embeddings are available in live mode. An attributed scouting corpus can populate `scouting_evidence`. Compose persists Qdrant in `qdrant-data`. |
| Repository files | Bundled Cricsheet data, official-source supplement CSVs, demo fixtures, generated JSONL chapters, and the published handbook PDF. |

In pgAdmin, use host `127.0.0.1`, port `5433`, and the local PostgreSQL
credentials above to inspect checkpoints. The historical and scouting tables
live in SQLite. To inspect the local historical build with the SQLite CLI:

```sh
make history
sqlite3 var/handbook.sqlite 'SELECT season, COUNT(*) FROM matches GROUP BY season;'
```

## Live setup with verified inputs

Create a local configuration file:

```sh
cp -n .env.example .env
mkdir -p data/live
python3 -m scripts.download_cricsheet data/live/ipl_json.zip
```

| Settings | What to configure |
| --- | --- |
| Model | Set `LLM_PROVIDER=openai` with `OPENAI_API_KEY`, or `LLM_PROVIDER=anthropic` with `ANTHROPIC_API_KEY`. Set `LLM_MODEL` to a model available to your account or leave it empty for the provider default. Update the example model if switching providers. |
| Auction data | Set `AUCTION_DATA_DIR=/inputs/live` in Compose. The host folder `data/live/` is mounted read-only under `/inputs/live`. |
| Email | Set `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, and `SMTP_FROM` from your provider. Use `SMTP_SECURITY=starttls` for STARTTLS or `ssl` for implicit TLS. Live startup checks SMTP configuration. |
| Search | Optional. Set `TAVILY_API_KEY` to enable Tavily. `BRAVE_API_KEY` enables Brave when no Tavily key is set. **Search · disabled** means neither provider is configured or the app is in offline mode. |
| Access | Live mode uses RBAC. Set `AUTH_SECURE_COOKIE=true` when serving behind HTTPS and preserve the browser’s Host header at the proxy. Keep the default demo deployment on loopback. |
| Vector search | Compose sets the internal `QDRANT_URL`. For a standalone API, set the URL yourself if using Qdrant and add `QDRANT_API_KEY` if the server requires it. |

Put these files in `data/live/` before starting live mode:

| File | Required contents |
| --- | --- |
| `auction_pool.csv` | Verified eligible players, Cricsheet IDs, country, overseas flag, role, batting hand, bowling style, and reserve price in crore. Use [the checked-in schema example](data/auction_pool.csv). |
| `franchises.json` | Verified purse, squad, overseas count, and configured squad and overseas limits. Use the shape of [the sample franchise file](data/franchises.json) and explicitly set `"synthetic": false`. |
| `ipl_json.zip` | The IPL JSON archive from Cricsheet. |
| `scouting.jsonl` | Optional qualitative evidence. Every live passage needs a source and `synthetic: false`. |

The checked-in list contains official IPL 2026 reserve prices. Verify that
the pool and franchise snapshot apply to the auction you intend to plan for.
Players without a registry match need an identity mapping before they can
contribute ball-by-ball statistics. [Official IPL 2026 auction list](https://www.iplt20.com/news/article/tata-ipl-2026-player-auction-list-announced)

Create an approver, then start the services using your `.env`:

```sh
docker compose build
docker compose run --rm --no-deps api python -m backend.app.core.auth upsert auction-lead --role approver
docker compose up -d --wait
```

| Role | Permissions |
| --- | --- |
| Viewer | Read run history, reports, franchise and player data, and the handbook. |
| Analyst | Viewer access plus starting scouting runs, answering clarification prompts, and using IPL Q&A. |
| Approver | Analyst access plus deciding the shortlist, bids, and outreach gates. |

Accounts and roles apply to one shared workspace. An approver can approve
their own run. Use `upsert` to change an account’s role or password. To disable
an account, run `docker compose exec api python -m backend.app.core.auth disable USERNAME`.
Both operations revoke the account’s sessions.

The outreach gate uses SMTP. An accepted message records SMTP acceptance.
Delivery to the recipient’s inbox is handled by the mail provider. The
current application has no calendar integration or auction replay endpoint.

## Local development

Prerequisites are `uv`, Python 3.11, Node.js 22 with npm, and Make.

```sh
make setup
make dev
```

`make dev` loads `.env` when present and starts the API on port 8000 and the
Vite frontend on port 5173. With no `.env`, the app defaults to fake mode.
For local live mode, set `AUCTION_DATA_DIR=./data/live`, use a local path for
any `HANDBOOK_ARCHIVE` override, and create an account:

```sh
.venv/bin/python -m backend.app.core.auth upsert auction-lead --role approver
```

## Handbook data and RAG

1. **Ingest.** The historical importer reads the IPL JSON archive, preserves
   registry IDs and aliases, and stores matches, innings, deliveries, and
   recorded squads. Match revisions make repeated imports idempotent.
   Supplemental CSVs carry source URLs, retrieval dates, seasons, and flags.
2. **Derive.** SQLite computes standings, batting, bowling and fielding stats,
   phase and venue aggregates, and matchups. Regulation stats exclude Super
   Overs. Phase and individual matchup samples use a 24-ball threshold.
3. **Publish.** The builder writes season, team-season, player, venue, and
   auction chapters to JSONL and the [published PDF](data/knowledge/ipl-handbook.pdf).
4. **Retrieve.** Startup extracts PDF passages, page numbers, and source
   links. The handbook search API supports season, team, player and document
   type filters plus optional recency weighting. Live Q&A can also use
   OpenAI semantic embeddings when configured.
5. **Ground the answer.** Live Q&A treats retrieved text as data and
   validates citation IDs and quoted excerpts before returning claims.
   Offline Q&A returns cited extracts. Scouting can cite typed SQL rows
   directly, including season, rate, and sample size.

The bundled archive covers 2022–2026. It contains Cricsheet match data under
the Open Data Commons Attribution License 1.0. Official IPL reports supply
three 2024 no-ball washouts, selected awards and auction facts, and the 2026
reference standings. Full historical auction prices, retentions, player hands
and bowling types, overseas designations, and official award lists have
gaps. Recorded match squads reflect the available match data.
[Downloads](https://cricsheet.org/downloads/) · [IPL JSON format](https://cricsheet.org/format/json/) ·
[Cricsheet licence](https://cricsheet.org/licensing/) · [Coverage and gaps](docs/DATA_GAPS.md)

```sh
make handbook validate-data
```

To refresh the source archive or use a different season range:

```sh
.venv/bin/python -m scripts.download_cricsheet data/live/ipl_json.zip
HANDBOOK_SEASONS=2022-2026 make handbook validate-data CRICSHEET_ARCHIVE=data/live/ipl_json.zip
docker compose up --build -d --wait
```

`HANDBOOK_SEASONS` accepts an inclusive range or comma-separated years. The
default five-season window advances in July. For a custom range, use an
archive covering those seasons and configure the same range in the API’s
environment. Set `HANDBOOK_ARCHIVE=/inputs/live/ipl_json.zip` in Compose’s
`.env` to use the downloaded archive in offline mode, or use its filesystem
path for a standalone API. Rebuild the PDF and API image together. The
validation report is written to `var/data-validation.md`.

## API and operations

| Endpoint | Purpose |
| --- | --- |
| `GET /health`, `GET /config` | Check readiness and integration setup. Live mode requires sign-in for `/config`. |
| `POST /runs`, `GET /runs`, `GET /runs/{id}` | Start scouting, list runs, and inspect state and usage. |
| `GET /runs/{id}/events`, `POST /runs/{id}/resume` | Stream state over SSE and submit approval or clarification with the current interrupt ID. |
| `GET /runs/{id}/report/{format}` | Download a Markdown or PDF dossier. |
| `GET /seasons`, `GET /seasons/{year}`, `GET /teams/{id}/seasons/{year}` | Discover the seasons and read standings, awards, matches or team squads. |
| `GET /players/{id}/history`, `GET /venues/{id}`, `GET /matches/{id}/deliveries` | Read historical player, venue and delivery data. |
| `GET /handbook/search`, `POST /chat` | Retrieve handbook passages and ask sourced IPL questions. |

The API returns an `X-Request-ID` header and structured errors. Agent logs
include run IDs, node timing and token counts. Run responses include token
totals and cost estimates. Configure `LLM_INPUT_USD_PER_M` and
`LLM_OUTPUT_USD_PER_M` for model pricing estimates. LangSmith tracing is
optional through `LANGSMITH_TRACING` and `LANGSMITH_API_KEY`.

```sh
docker compose ps
docker compose logs --tail=150 api postgres qdrant
curl -fsS http://localhost:8000/health
```

If Compose reports that the API exited, inspect the API logs for the startup
error. If health returns `setup_required`, sign in and read the configuration
issues in the UI. Check the input files, model settings and SMTP configuration.
For a brief-provider error during a run, check model access and credentials,
then start a new run. Recreate the API after updating container environment
variables:

```sh
docker compose up -d --force-recreate api
```

Use the same mode override as the original launch if running the offline demo.

## Verification and code map

```sh
make lint typecheck test eval validate-data
npm --prefix frontend run build
```

The original scouting suite checks 16 briefs and 24 retrieval queries.
The expanded handbook evaluation checks 11 historical briefs against stored
statistics and compares retrieval on the original and historical query sets.
Historical retrieval scored **1.000 Hit@3 and 1.000 MRR@5** on 12 labelled
queries. Original handbook queries scored **0.867 Hit@3 and 0.780 MRR@5** after
expansion, down from **1.000 and 0.822**. The Compose smoke check verified
resuming an approval after an API restart and exporting a dossier.
[Scouting evaluation](eval/REPORT.md) · [Historical evaluation](eval/HISTORY_REPORT.md)

| Capability | Implementation |
| --- | --- |
| LangGraph and durable approval gates | [Workflow](backend/app/graph/workflow.py) |
| Specialist agents and deterministic bid rules | [Scouting agents](backend/app/agents/scouting.py) · [Auction agents](backend/app/agents/auction.py) |
| Historical ingestion, derived metrics, and read tools | [Historical data package](backend/app/history) · [Validation script](scripts/validate_history.py) |
| Handbook and Qdrant retrieval | [RAG package](backend/app/rag) · [PDF builder](scripts/build_ipl_handbook.py) |
| Providers and external tools | [LLM wrapper](backend/app/core/llm.py) · [Search and scouting tools](backend/app/tools/scouting.py) · [SMTP](backend/app/tools/outreach.py) |
| API, RBAC and live activity | [FastAPI](backend/app/api/main.py) · [Accounts](backend/app/core/auth.py) · [React workspace](frontend/src/main.tsx) |
| Testing and operations | [Tests](backend/tests) · [CI](.github/workflows/ci.yml) · [Compose](docker-compose.yml) · [Architecture notes](docs/architecture.md) |
