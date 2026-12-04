# Architecture

```mermaid
flowchart TD
    UI["React war room"] <-->|HTTP and SSE| API["FastAPI"]
    API --> Supervisor["LangGraph supervisor"]
    Supervisor --> Brief["Provider-backed brief extraction"]
    Brief --> Discovery["Discovery"]
    Discovery --> Analyst["Analyst"]
    Analyst --> Shortlist["Shortlist approval"]
    Shortlist --> Budget["Budget and bidding"]
    Budget --> Bids["Bid approval"]
    Bids --> Drafts["Email drafts"]
    Drafts --> Outreach["Recipient review and approval"]
    Outreach --> SMTP["Authenticated TLS SMTP"]
    Outreach --> Report["Report and PDF"]
    SMTP --> Report
    Discovery --> Stats["SQLite phase stats"]
    Analyst --> RAG["BM25 and Qdrant vector retrieval"]
    API --> Handbook["IPL Handbook Q&A"]
    Handbook --> Qdrant["Qdrant · PDF chunk vectors"]
    RAG --> Qdrant
    Supervisor --> Checkpoints["SQLite or Postgres checkpoints"]
```

Approval uses the current interrupt ID to reject stale submissions. A persisted
email attempt is keyed to the run and player. A repeated invocation returns a
recorded acceptance or flags the previous attempt for operator review. This
handles the possibility that the process lost its connection after the SMTP
server accepted the message.

Runtime uses a verified auction input directory. Supplemental search is
optional and web results never supply player eligibility, prices or contact
addresses. The user explicitly provides the recipient during review.

## Historical IPL dataset

```mermaid
flowchart LR
    Cricsheet["Cricsheet IPL JSON"] --> Import["Idempotent match ingestion"]
    IPL["Attributed IPL CSV supplements"] --> Import
    Import --> History["SQLite handbook.sqlite"]
    History --> Compute["Season, phase, venue, matchups and standings"]
    Compute --> History
    History --> Verify["Per-season reconciliation"]
    History --> Docs["JSONL chapters and handbook PDF"]
    Docs --> Retrieval["PDF chunks, metadata, BM25 and Qdrant"]
    History --> API["Season, team, player and venue APIs"]
    Retrieval --> API
    History --> Agents["Historical scouting and price context"]
    API --> Explorer["React handbook and IPL Q&A"]
```

Match ingestion uses a source revision hash and transactions by match. The
player registry provides IDs, and aliases preserve display names. Regulation
and Super Over deliveries share the raw store. Regulation aggregations use
a separate view of the records. Supplemental figures carry their own source
URL and retrieval date.

`/handbook/search` accepts season, team, player ID, document type and recency
filters. The API serves source page links from the published handbook. Historic
scouting claims cite season and phase row IDs. The shortlist exposes those
rows, their rates and their sample sizes. LangGraph continues to own run
state and approval persistence. Read endpoints on the historical database
follow the live application's RBAC. Offline Compose supplies the same historical
data and a local demo session.
