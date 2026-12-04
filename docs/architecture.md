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
