# AuctionForge

Scout IPL auction targets using real auction inputs and historical Cricsheet
deliveries. Review the shortlist, approve bid ceilings and send approved
outreach through your email provider. LangGraph checkpoints approvals in
Postgres with Compose and SQLite with local development.

## Configure and launch with live integrations

```sh
cp -n .env.example .env
```

Set these in `.env`:

- **Model**. Set `LLM_PROVIDER=openai` and `OPENAI_API_KEY`, or set
  `LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY`. Use `LLM_MODEL` to
  override the default. Optional `TAVILY_API_KEY` enables Tavily for supplemental search.
  `BRAVE_API_KEY` enables Brave Search when no Tavily key is configured.
- **Email**. Enter your provider's `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`,
  `SMTP_PASSWORD` and verified sender address as `SMTP_FROM`. Set
  `SMTP_SECURITY=starttls` for STARTTLS or `ssl` for implicit TLS. Use a
  provider-issued SMTP credential and keep it in the ignored `.env` file.
  [Python SMTP client documentation](https://docs.python.org/3/library/smtplib.html)
- **Auction inputs**. Set `AUCTION_DATA_DIR=/inputs/live` for Compose. Place
  the following files in the project's `data/live/` directory.

| File | Required contents |
| --- | --- |
| `auction_pool.csv` | Verified eligible players with Cricsheet IDs, country, overseas status, role, batting hand, bowling style, base price in crore and optional age. Use `data/auction_pool.csv` as a schema reference. |
| `franchises.json` | Verified purse, overseas count and current squad for each franchise. Set `"synthetic": false`. Supply `assumptions.max_squad` and `assumptions.max_overseas`. Squad-member roles may be omitted when unpublished. |
| `ipl_json.zip` | IPL JSON archive from Cricsheet. Run `python3 -m scripts.download_cricsheet data/live/ipl_json.zip` to fetch it. |
| `scouting.jsonl` | Optional sourced scouting evidence using the corpus schema. With no corpus, the shortlist cites historical statistics. |

The current CSV contains the official **IPL 2026** auction entries and their
published reserve prices. The linked PDF has 369 numbered entries, while
the original announcement reported 350. The CSV preserves the linked PDF's
row numbers and source URL. Unmatched Cricsheet identities receive an
`ipl2026-` ID and cannot contribute ball-by-ball stats until matched.
The configured franchise snapshot can be from a different season.
Replace both CSV copies with the verified 2027 player list when available.
The IPL advisory dated 25 November 2026 schedules that release for
4 December 2026. [Official 2026 list](https://www.iplt20.com/news/article/tata-ipl-2026-player-auction-list-announced) · [2027 auction register](https://www.iplt20.com/news/article/1-220-players-feature-on-auction-register-for-tata-ipl-2027-player-auction) · [Cricsheet downloads](https://cricsheet.org/downloads/)

```sh
docker compose up --build -d --wait
```

Open [AuctionForge](http://localhost:5173) or [API docs](http://localhost:8000/docs).
If those ports are in use, run
`API_PORT=8001 UI_PORT=5174 docker compose up --build -d --wait` and open
[port 5174](http://localhost:5174).

For local development, set `AUCTION_DATA_DIR=./data/live` in `.env`, then run
`make setup` and `make dev`. Keep the local app on loopback. For access through an HTTPS reverse proxy,
set `AUTH_SECURE_COOKIE=true` and preserve the browser's Host header.

## Accounts and roles

The live app requires sign-in. Build the images and create an approver in the
shared application volume before applying the update. The password prompt
does not echo input.

```sh
docker compose build
docker compose run --rm --no-deps api python -m backend.app.core.auth upsert auction-lead --role approver
docker compose up -d --wait
```

For local development, use
`.venv/bin/python -m backend.app.core.auth upsert auction-lead --role approver`.
Repeat the command with a different username to create another account. The
roles are cumulative and apply to a shared workspace.

| Role | Permissions |
| --- | --- |
| Viewer | Read runs, reports, player and franchise data, and the handbook |
| Analyst | Viewer access, plus start scouting runs, answer clarification prompts, and use IPL Q&A |
| Approver | Analyst access, plus approve or reject shortlists, bids, and outreach |

Use `upsert` again to reset a password or change a role. Use
`docker compose exec api python -m backend.app.core.auth disable USERNAME`
to disable an account. Both operations revoke existing sessions. Account
administration requires access to the host or API container. The app records
the authenticated actor on approval decisions. Roles apply across the workspace,
including run history. A configured approver can approve runs they initiated.

## Send an email

Start a scouting run, approve the shortlist and approve bid ceilings. At the
outreach gate, review or edit the email body. Enter a verified address for
each message you want to send and click **Approve and send email**. Empty
addresses skip individual drafts. **Skip email** completes the run without
contacting anyone.

AuctionForge records SMTP acceptance when the mail server accepts a message.
Inbox delivery depends on your provider. If acceptance is uncertain, check
the provider logs before starting another send. The same run and draft ID
will never automatically send a second message.

## Architecture and verification

| Capability | Code |
| --- | --- |
| LangGraph, typed agent state and durable approvals | [Workflow](backend/app/graph/workflow.py) |
| Historical analytics, RAG and citations | [Statistics](backend/app/data/store.py), [retrieval](backend/app/rag/index.py), [Qdrant](backend/app/rag/vector.py) |
| Real provider integrations | [Model](backend/app/core/llm.py), [search](backend/app/tools/scouting.py), [SMTP](backend/app/tools/outreach.py) |
| Live activity, review and receipts | [React workspace](frontend/src/main.tsx), [FastAPI](backend/app/api/main.py) |
| Engineering and quality | [JSON logs](backend/app/core/observability.py), [CI](.github/workflows/ci.yml), [evaluation](eval/REPORT.md) |

```sh
make lint typecheck test eval
npm --prefix frontend run build
```

Unit tests and offline evaluations use repository fixtures. The app shows
**Live setup required** when auction data, model or SMTP settings are missing.
Scouting and outreach become available after setup.

See [architecture](docs/architecture.md) and the [operator walkthrough](docs/demo-script.md).


## IPL Handbook and Q&A

Open **Handbook** to browse standings, recorded match squads, player history
and venue profiles. The season catalog covers 2022–2026. **IPL Q&A** retrieves
from the [IPL Handbook PDF](data/knowledge/ipl-handbook.pdf). Citations open the
passage and its PDF page. The original 2026/27 auction and rules chapters are
included. The PDF summarizes the dataset. Raw deliveries and complete metric
rows are in SQLite and available through the API.

### Offline launch

```sh
LLM_PROVIDER=fake docker compose up --build -d --wait
```

Open [AuctionForge](http://localhost:5173). The loopback demo enters as
`offline-demo` with approver access. It uses real historical matches and the
labelled sample auction pool and purse. It requires no model, search or email
credentials. The first image build requires access to dependency registries
or a populated build cache. After building, the services and historical data
run locally. Live provider mode uses the configured verified inputs and RBAC.

Try **Most consistent death-overs seamer across the last 3 seasons** in the war
room. Rankings use phase rates with at least 24 balls in at least two seasons,
account for variation and confidence, and show the underlying season records.
A named venue or opponent can add a historical split when it meets the same
minimum sample.
A historical brief without a bid cap uses the selected franchise's purse.
Known historical sales and subsequent season performance are returned in the
bid and budget payloads. Bid ceilings still follow the existing purse and
reserve-price policy.

### Reproduce and validate the data

```sh
make setup
make handbook
make validate-data
make lint typecheck test eval
```

The build uses the bundled Cricsheet archive slice by default. To refresh
from the upstream IPL JSON archive or select a different year range:

```sh
.venv/bin/python -m scripts.download_cricsheet data/live/ipl_json.zip
HANDBOOK_SEASONS=2022-2026 make handbook validate-data CRICSHEET_ARCHIVE=data/live/ipl_json.zip
docker compose up --build -d --wait
```

Set `HANDBOOK_SEASONS` to an inclusive range or comma-separated list. With
no override, the app uses a five-season window and advances it in July.
When changing that setting, pass it to both the build and API and use an
archive containing those seasons. Set `HANDBOOK_ARCHIVE=/inputs/live/ipl_json.zip`
in Compose's `.env` to use the downloaded archive in offline mode, or use the
local filesystem path for a non-container API. Rebuild the PDF and API image
together.
Historical data is in the separate `var/handbook.sqlite` database. Startups
apply idempotent SQL and refresh the derived tables. No migration of LangGraph
checkpoints or the auction database is required. Use a new historical
database path if you need to rebuild without any retained inputs.

Cricsheet supplies regular-season and playoff match records, deliveries,
registry identities and recorded match squads. The bundled ZIP is a
2022–2026 slice of the IPL download, attributed to Cricsheet under the
Open Data Commons Attribution License 1.0. SQLite computes the season and
phase stats, standings, venue averages and matchup tables from those records.
Official IPL sources supply the three 2024 washouts, verified award and
auction entries, published squad metadata where available, and the 2026
reference standings. See the coverage, supplementary CSV schemas and known
gaps. [Cricsheet downloads](https://cricsheet.org/downloads/) ·
[JSON format](https://cricsheet.org/format/json/) ·
[Cricsheet licensing](https://cricsheet.org/licensing/) ·
[Data coverage and gaps](docs/DATA_GAPS.md)

### Evaluation

The historical retrieval benchmark compares the original eight PDF sections
with the expanded handbook. The report includes Hit@3, MRR@5 and eleven
historical briefs checked against the underlying database. The original
scouting benchmark tests 16 briefs and 24 labelled retrieval queries.
[Historical evaluation](eval/HISTORY_REPORT.md) ·
[Scouting evaluation](eval/REPORT.md)

### Vector storage

Compose starts a dedicated Qdrant service with a named data volume. The API
stores hashed text vectors in the `ipl_handbook_lexical` collection and
OpenAI semantic embeddings in `ipl_handbook_semantic`. If a scouting
corpus is supplied, its vectors use `scouting_evidence`. Qdrant point
payloads preserve citation metadata, including the PDF page where applicable.
Postgres continues to store LangGraph checkpoints and SQLite stores the
scouting statistics. The API can use local retrieval when Qdrant is
unavailable.

Inspect the local collections in the [Qdrant dashboard](http://localhost:6335/dashboard).
The port is bound to loopback. For a non-Compose API, `QDRANT_URL` is optional.
If your Qdrant server requires authentication, provide its key through
`QDRANT_API_KEY` in the API environment.
