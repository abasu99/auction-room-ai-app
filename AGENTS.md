# ROLE

You are a senior AI engineer. Build, end to end, a production-quality hackathon project called **AuctionForge**, working autonomously inside this repository. Plan first, then implement in phases, committing after each phase. Run tests and fix failures yourself. Do not stop at scaffolding; deliver a working, demoable system.

# PROJECT SUMMARY

AuctionForge is an AI "war room" for an IPL franchise's analyst/head coach ahead of the IPL 2027 mini-auction (16 Dec 2026, Goa; mini-auction, no Right-to-Match). The user types a natural-language brief, for example:
"We lost our death-overs specialist. Find an Indian seamer under Rs 4 Cr who is strong at the death, and tell me who we can realistically afford."
A LangGraph multi-agent system turns the brief into an evidence-backed shortlist, budget-aware bid ceilings and a board-ready dossier, with human approval gates and a durable, resumable workflow.

# HACKATHON HARD REQUIREMENTS (all must be clearly demonstrable)

1. **LangGraph is mandatory** as the orchestration layer.
2. **Multi-agent orchestration**: a supervisor plus specialist agents with typed shared state.
3. **Durable workflows with human-in-the-loop**: use LangGraph checkpointing (Postgres in docker-compose, SQLite for local dev) and `interrupt()` for approval gates. A workflow must survive a server restart and resume from its checkpoint.
4. **Production-grade RAG**: ingestion, chunking, embeddings, hybrid retrieval, reranking, citations and a retrieval evaluation.
5. **External integrations/tools**: stats tool, purse/squad tool, web-search tool (pluggable, mockable), and calendar/email outreach tool (mockable behind an interface).
6. **Production engineering**: retries/timeouts/fallbacks, structured logging, tracing (Langfuse or LangSmith, optional via env flag), token/cost tracking per run, config via env vars, Docker, tests, CI, an eval harness.
7. **Great UX**: a frontend that shows live what the agents are doing.

# TECH STACK

- Backend: Python 3.11+, FastAPI, LangGraph, LangChain core, Pydantic v2, SQLAlchemy/Alembic only if needed. Use `uv` or pip with a pinned `requirements.txt`.
- LLM access: provider-agnostic via a thin `llm.py` wrapper configured with env vars (`LLM_PROVIDER`, `LLM_MODEL`, API key). Support OpenAI and Anthropic. Include a **deterministic fake LLM mode** (`LLM_PROVIDER=fake`) so tests and demos run with no API key.
- Data/stats: DuckDB or SQLite for ball-by-ball analytics.
- Vector store: pgvector (preferred, since Postgres is already present) or ChromaDB. Embeddings via a provider wrapper with a local fallback (e.g. sentence-transformers) so it runs offline.
- Frontend: React + Vite + TypeScript + Tailwind. Stream agent events over WebSocket or SSE.
- Infra: docker-compose (api, frontend, postgres), `.env.example`, Makefile with `make setup|ingest|dev|test|eval`.

# DATA

1. **Cricsheet ball-by-ball data** (https://cricsheet.org/downloads/, e.g. the IPL JSON zip; verify the current URLs). Write `scripts/download_cricsheet.py` and `scripts/ingest_cricsheet.py` to load matches, innings, deliveries and players into the database.
2. Compute and persist per-player, **per-phase** (powerplay 1-6, middle 7-15, death 16-20) stats:
   - Batters: runs, balls, strike rate, boundary %, dot-ball %, dismissal rate, and performance vs pace and vs spin.
   - Bowlers: overs, economy, wickets, bowling average and strike rate, dot-ball %, boundary-conceded %, and death-over economy.
   - Minimum-sample thresholds and a confidence score so small samples are not over-trusted.
3. **Auction pool**: ingest `data/auction_pool.csv` with columns `player_id,name,country,is_overseas,role,batting_hand,bowling_style,base_price_cr,age`. Real pool data may be unavailable, so ship a clearly labelled **synthetic sample pool** built from real Cricsheet player names, and make the real file a drop-in replacement.
4. **Franchise state**: `data/franchises.json` with 10 teams, each with remaining purse (Rs Cr), current squad, and the number of overseas players. Defaults are configurable: max squad 25, max overseas 8. Mark them as assumptions to verify, not facts.
5. **RAG corpus**: `data/docs/` containing scouting-style documents (player profile write-ups, match-report-style summaries, injury/workload notes). If real text is unavailable or has licensing issues, generate synthetic documents programmatically from the stats and label every one as `synthetic: true` in metadata. Never present synthetic content as real reporting, and never fabricate real-world injury or contract claims about named real players. Keep generated notes limited to what the statistics support.

# AGENT ARCHITECTURE (LangGraph)

Shared typed state (`AuctionState`): `brief`, `profile` (role, phase, budget_cap_cr, constraints), `longlist`, `shortlist`, `evidence` (retrieved chunks with citations), `budget_analysis`, `bid_plan`, `approvals`, `dossiers`, `events`, `errors`, `usage`.

Agents/nodes:

- **Supervisor/Router**: routes between agents, handles re-planning and the end state.
- **Brief agent**: converts the brief into a structured `PlayerProfile` (Pydantic, with validation and a clarifying question if the brief is ambiguous).
- **Discovery agent**: SQL/stat tool queries over the pool and stats to build a longlist.
- **Analyst agent**: compares candidates on phase-wise metrics, calls the RAG retriever for qualitative evidence, and produces a ranked shortlist where **every claim carries a citation** (stat query ID or doc chunk ID).
- **Budget agent**: checks purse, squad size, overseas slots and role balance. It flags unaffordable or constraint-violating picks.
- **Bidding strategy agent**: sets a max-bid ceiling and a fallback order per target, with reasoning.
- **Outreach/Scheduling agent**: drafts approach emails and schedules trial/video calls through a `CalendarTool` interface (mock implementation plus an optional Google Calendar implementation).
- **Report agent**: generates a one-page dossier per shortlisted player and a board summary (Markdown and PDF export).

Human-in-the-loop gates (using `interrupt()` and resume via API):

1. Approve or edit the shortlist.
2. Approve each bid ceiling.
3. Approve outreach drafts before anything is "sent".
   The graph must pause, persist and resume after a process restart.

**Live auction simulation mode**: a replay endpoint emits events such as "Player X sold to Team Y for Rs Z Cr". The Budget and Bidding agents re-plan: update purse and squad state, re-rank the remaining targets and surface what changed. This is the demo's centerpiece.

# RAG REQUIREMENTS

- Chunking with metadata (`player_id`, `doc_type`, `source`, `synthetic`, `date`).
- Hybrid retrieval (BM25 plus vector) with a reranker (cross-encoder, or an LLM rerank fallback).
- Metadata filtering by player and role.
- Answers must include inline citation IDs, and the UI must let the user click a citation to see the source chunk.
- Faithfulness guard: the Analyst may only assert qualitative claims supported by retrieved text. Otherwise it must say "no supporting evidence found".
- Retrieval eval: a labelled set of 20+ queries with expected chunk IDs, reporting hit@k and MRR.

# API (FastAPI)

- `POST /runs` (create from brief), `GET /runs/{id}`, `POST /runs/{id}/resume` (with approval payload), `GET /runs/{id}/events` (SSE/WebSocket stream), `POST /simulate/auction` (start replay), `GET /players/{id}`, `GET /franchises/{id}`, `GET /health`.
- Pydantic request/response models, OpenAPI docs, consistent error format, request IDs.

# FRONTEND

- Brief input panel with sample briefs.
- **Live agent activity feed** (agent name, tool call, status, duration, tokens).
- Shortlist board with per-player cards: phase-wise stat charts (Recharts) and cited evidence.
- Purse and squad tracker with overseas-slot meter.
- Approval panel for the three human gates (approve, edit, reject).
- Auction replay view showing re-planning diffs.
- Run history page, error and loading states, and a responsive layout.

# PRODUCTION ENGINEERING

- Retries with exponential backoff and timeouts on LLM and tool calls, plus graceful fallbacks (for example, if rerank fails, fall back to vector order and note it in the events).
- Structured JSON logging with a run ID on every line.
- Optional Langfuse/LangSmith tracing behind env flags.
- Token and cost accounting per agent and per run, shown in the UI and in `GET /runs/{id}`.
- Input validation and prompt-injection hygiene: treat retrieved text and web results as untrusted data, never as instructions.
- No secrets in the repo. Provide `.env.example`.
- Tests with pytest: unit tests for stat computations (include hand-checked small fixtures), tool tests, graph tests with the fake LLM, an interrupt/resume test, and an API test. Add a GitHub Actions CI workflow for lint (ruff), type-check (mypy or pyright) and tests.
- Eval harness `make eval`: 15+ briefs with property-based checks (for example, shortlist respects the budget cap, role and overseas constraints, every claim is cited), plus the RAG retrieval metrics. Output a Markdown report.

# REPOSITORY STRUCTURE

```
auctionforge/
  backend/app/{api,agents,graph,tools,rag,data,core}/
  backend/tests/
  frontend/
  scripts/
  data/{docs,sample}/
  eval/
  docs/ (architecture.md with a Mermaid diagram, demo-script.md)
  docker-compose.yml  Makefile  README.md  .env.example  AGENTS.md
```

# WORKING RULES

1. Start by writing `docs/PLAN.md` with the milestone breakdown, then implement the milestones in order, committing after each one with a clear message:
   - M1: data ingestion and phase-wise stats, with tests.
   - M2: LLM wrapper (including fake mode), tools, Brief, Discovery and Analyst agents.
   - M3: RAG pipeline with citations and a retrieval eval.
   - M4: Budget, Bidding, Outreach and Report agents, checkpointing and `interrupt()` gates.
   - M5: FastAPI endpoints with event streaming.
   - M6: Frontend.
   - M7: Live auction simulation and re-planning.
   - M8: Observability, evals, CI, Docker, README and the demo script.
2. Everything must run **offline with `LLM_PROVIDER=fake` and sample data**, so a reviewer can run `docker compose up` and see a full demo without any API keys. Real-LLM mode is an env-var switch.
3. If a network download or external service is unavailable in your environment, do not stall: implement the integration behind an interface, add a mock, document it, and continue.
4. Prefer simple, readable, typed code. No dead code, no TODO stubs left in the final state, and no invented statistics. Every number shown to the user must come from the database or a cited document.
5. Be honest in the README about what is synthetic, mocked or assumed (for example, the auction pool, the purse values and the scouting docs).
6. After each milestone, run the tests and linters and fix all failures before continuing. At the end, report what works, what is mocked and how to run the demo.

# ACCEPTANCE CRITERIA (definition of done)

- `docker compose up` starts the api, frontend and postgres, and the sample brief above produces a cited shortlist, bid plan and dossier end to end.
- Killing and restarting the API mid-run (while paused at an approval gate) and then resuming completes the run correctly.
- The auction replay triggers a visible re-plan with updated purse and rankings.
- `make test` and `make eval` pass. The README includes setup steps, an architecture diagram, screenshots or a GIF, the eval results and known limitations.
- The README maps each hackathon requirement to where it is implemented in the code.
