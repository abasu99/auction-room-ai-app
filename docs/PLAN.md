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

## Five-season handbook expansion

The [implementation brief](ipl-handbook.pdf) records the starting handbook
format and the planned work. The published corpus is in `data/knowledge/`.

| Phase | Verified outcome |
| --- | --- |
| 1. Import | Idempotent Cricsheet ingestion separates historical storage from the existing auction database. |
| 2. Compute | Five seasons of metrics reconcile. Official match reports supply the three 2024 no-ball washouts. |
| 3. Publish | Season, team, player and venue chapters expand the PDF and retain the 2026/27 auction sections. |
| 4. Retrieve | Metadata scopes and optional recency are available in the hybrid index. |
| 5. Scout | Historical briefs cite season-level metrics and use verified past sale prices where available. |
| 6. Serve | Historical APIs and the handbook explorer work in offline Compose. |
| 7. Verify | Unit, API, retrieval and historical brief evaluations pass. |
| 8. Document | The README and coverage inventory describe data lineage, gaps and rebuild commands. |

[Data coverage](DATA_GAPS.md) · [Historical evaluation](../eval/HISTORY_REPORT.md)
