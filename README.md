# AuctionForge

AuctionForge is an IPL auction workspace for scouting, approving and
re-planning an auction board. The offline scenario starts with real Cricsheet
deliveries and uses synthetic auction inputs. No provider credentials are
needed. The supplied scenario assumes a mini-auction on 16 December 2026 in
Goa without Right-to-Match.

## Launch

```sh
docker compose up --build -d --wait
```

Open [the war room](http://localhost:5173) or [FastAPI docs](http://localhost:8000/docs).
Run the pre-filled brief and approve the shortlist. At the bid gate, simulate
the top target's sale to see the purse, squad, rankings and ceilings change.
Review the revised bids and outreach drafts, then export the Markdown or PDF dossier.
The first build downloads dependencies and images. The fake-mode workflow runs
without external service calls after setup.

![AuctionForge war room](docs/war-room.png)

For a local run with SQLite, install Python 3.11, Node.js 22 and uv, then run:

```sh
make setup
make ingest
LLM_PROVIDER=fake make dev
```

The API also initializes the bundled stats database on first launch. To use
the full IPL archive or a replacement pool, run:

```sh
.venv/bin/python -m scripts.download_cricsheet
.venv/bin/python -m scripts.ingest_cricsheet var/ipl_json.zip --pool data/auction_pool.csv
.venv/bin/python -m scripts.generate_docs
```

See the [demo script](docs/demo-script.md) for the restart walkthrough.

## Architecture and requirements

```mermaid
flowchart LR
    UI["React · SSE"] <--> API["FastAPI"]
    API --> G["LangGraph supervisor"]
    G --> A["Brief · Discovery · Analyst"]
    A --> H["Shortlist approval"]
    H --> B["Budget · Bidding"]
    B --> I["Bid approval"]
    I --> O["Outreach draft and approval"]
    O --> R["Board and dossiers"]
    API --> S["Replay sale"]
    S --> B
    G --> C["Checkpoint store"]
```

See [architecture](docs/architecture.md) for storage and routing details.

| Hackathon requirement | Implementation |
| --- | --- |
| LangGraph and multi-agent orchestration | [Typed state, supervisor and graph](backend/app/graph/workflow.py), [scouting agents](backend/app/agents/scouting.py), [auction agents](backend/app/agents/auction.py) |
| Durable human approvals | [LangGraph interrupts](backend/app/graph/workflow.py), [restart test](backend/tests/test_api.py), [Compose Postgres](docker-compose.yml) |
| RAG and citations | [Chunking, BM25, vector fusion and reranking](backend/app/rag/index.py), [pgvector](backend/app/rag/vector.py), [labelled evaluation](eval/retrieval.json) |
| External tools | [Stats, franchise and Brave Search](backend/app/tools/scouting.py), [mock and Google Calendar](backend/app/tools/outreach.py), [provider wrapper](backend/app/core/llm.py) |
| Engineering and evaluation | [JSON logs](backend/app/core/observability.py), [configuration](.env.example), [CI](.github/workflows/ci.yml), [tests](backend/tests), [eval harness](eval/run.py) |
| Live UX and simulation | [React workspace](frontend/src/main.tsx), [SSE and replay routes](backend/app/api/main.py), [sale validation](backend/app/tools/replay.py) |

## Checks and results

```sh
make lint typecheck test eval
npm --prefix frontend run build
python -m scripts.verify_compose  # requires the running Compose stack
```

The offline evaluation passed **16 of 16** briefs. Retrieval hit@5 and MRR@5
were both **1.000** on **24** labelled queries. The queries share player names
and phase and discipline terms with the documents. See the [eval report](eval/REPORT.md).

## Data and limits

- Ball-by-ball records come from the bundled 2024 Cricsheet IPL sample. Bowling
  styles are supplied by the sample pool, so pace/spin batting splits cover
  deliveries with known style. [Cricsheet](https://cricsheet.org/downloads/)
- The pool, bids, purse, squad and roster limits are demonstration assumptions.
  Verify the actual auction date, venue, pool, RTM rules and roster limits
  before real use. Bid ceilings are scenario heuristics.
- Scouting notes are generated from the underlying statistical records. Their
  metadata identifies them as synthetic and links to the stat source.
- Drafts and calendar receipts are local mocks by default. Optional Google
  Calendar places a private hold using a supplied OAuth token. Draft email
  delivery is simulated.
- Optional OpenAI or Anthropic brief extraction and reranking, Brave Search and LangSmith
  tracing are configured in `.env.example`. Provider prices are configurable.
  Fake token counts are estimates. Qualified player ranking and report text use
  deterministic rules. The demo uses a single API worker and a local run registry.
