# AuctionForge implementation plan

The offline demo uses a bundled Cricsheet match sample, synthetic auction inputs and deterministic providers. Each milestone closes with tests, Ruff, type checking and a Git commit.

| Milestone | Deliverable | Status |
| --- | --- | --- |
| M1 | Cricsheet ingestion, SQLite phase aggregates, sample pool and franchises, hand-checked statistics tests | Complete |
| M2 | Validated briefs, provider wrapper, stats, franchise and search tools, discovery and analysis | Complete |
| M3 | Document generation and ingestion, hybrid retrieval, reranking, citations and labelled retrieval evaluation | Complete |
| M4 | LangGraph supervisor, budget and bid planning, outreach, PDF and Markdown reports, durable approval gates | Complete |
| M5 | Typed FastAPI endpoints, run history, SSE and API integration tests | Complete |
| M6 | Responsive React analyst workspace with charts, citations, approvals and event feed | Complete |
| M7 | Live auction replay with purse and squad updates, revised targets and visible diffs | Complete |
| M8 | Observability, brief evaluation, CI, Compose, architecture, setup and demo documentation | Complete |

Final verification includes a server restart during approval, a replay with changed rankings and purse, the build, tests and evaluation.

## Acceptance verification

- Compose built and started the frontend, API and Postgres with pgvector.
- Chrome completed citation review, auction replay, an API container restart,
  all three approvals, PDF export and run history.
- The reusable Compose smoke test also passed against the Postgres-backed stack.
- Six pytest tests, Ruff, mypy, TypeScript and the Vite production build passed.
- Sixteen brief evaluations passed. The 24 labelled retrieval queries scored
  1.000 hit@5 and 1.000 MRR@5.
