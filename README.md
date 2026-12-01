# AuctionForge

Scout IPL auction targets using real auction inputs and historical Cricsheet
deliveries. Review the shortlist, approve bid ceilings and send approved
outreach through your email provider. LangGraph checkpoints approvals in
Postgres with Compose and SQLite with local development.

## Configure and launch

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
`make setup` and `make dev`. Keep the app on loopback or deploy it behind
authenticated access. The local app does not implement user accounts.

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
| Historical analytics, RAG and citations | [Statistics](backend/app/data/store.py), [retrieval](backend/app/rag/index.py), [pgvector](backend/app/rag/vector.py) |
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


## IPL Q&A

Open **IPL Q&A** in the app navigation. The application extracts the text
and official publication links from the [IPL Handbook PDF](data/knowledge/ipl-handbook.pdf)
at startup. The handbook covers the 2027 auction and franchise announcements,
the 2025–27 player regulations, and selected 2026 material. Citations show
the retrieved passage, its PDF page, and the original IPL publication.

To update the handbook, edit the attributed summaries in
[`data/knowledge/ipl.jsonl`](data/knowledge/ipl.jsonl) and generate the PDF:

```sh
.venv/bin/python -m scripts.build_ipl_handbook
docker compose up --build -d --wait
```

The JSONL is an editorial input to the PDF builder. The Docker image ships the
PDF as its Q&A corpus. At runtime, the app chunks the extracted PDF text,
combines local hybrid retrieval with OpenAI semantic embeddings when an OpenAI
key is available, and validates cited IDs and excerpts before returning claims.
`make eval` includes the PDF retrieval benchmark. Questions are independent
and the transcript lasts while the Q&A panel is open.
# auction-room-ai-app
