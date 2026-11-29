# Architecture

```mermaid
flowchart TD
    UI["React war room"] <-->|HTTP and SSE| API["FastAPI"]
    API --> Supervisor["LangGraph supervisor"]
    Supervisor --> Brief["Brief and clarification"]
    Brief --> Discovery["Discovery"]
    Discovery --> Analyst["Analyst"]
    Analyst --> Shortlist["Shortlist interrupt"]
    Shortlist --> Budget["Budget"]
    Budget --> Bidding["Bidding"]
    Bidding --> Bids["Bid ceiling interrupt"]
    Bids --> Drafts["Outreach drafts"]
    Drafts --> Outreach["Outreach interrupt"]
    Outreach --> Report["Report and PDF"]
    API --> Sale["Auction sale"]
    Sale --> Budget
    Discovery --> Stats["SQLite phase stats"]
    Analyst --> RAG["BM25, vector retrieval and reranking"]
    Analyst --> Search["Optional Brave Search"]
    Supervisor --> Checkpoints["SQLite locally or Postgres in Compose"]
    RAG --> Vectors["Local embeddings or pgvector"]
    Outreach --> Calendar["Mock calendar or Google Calendar"]
```

Each agent returns typed state updates. The supervisor selects the next node.
Human gates use LangGraph interrupts. The API requires the current interrupt
ID, so a delayed or duplicate decision cannot act on a later gate. The run
registry, statistics and mock outreach receipts are persisted in an application
volume. Replay records the buyer's purse and roster and invalidates the prior bid
gate. The graph runs Budget and Bidding again and checkpoints a fresh gate.

The sample ranks players by phase-specific economy or strike rate with a
24-ball floor and confidence shrinkage. The analyst emits structured
statistical statements and retrieves supporting chunks about that exact
statistic. Retrieved text and web results are treated as data. Search results
are supplemental and excluded from scoring and factual claims.
