from pathlib import Path

from langgraph.types import Command
from langchain_core.runnables import RunnableConfig

from backend.app.agents.auction import render_pdf
from backend.app.data.store import ROOT, ingest
from backend.app.graph.workflow import Workflow, checkpoints, default_evidence
from backend.app.tools.scouting import StatsTool

BRIEF = "Find an Indian seamer under Rs 4 Cr strong at the death."


def test_restart_at_approval(tmp_path: Path) -> None:
    database = tmp_path / "stats.sqlite"
    ingest(database, ROOT / "data/sample", ROOT / "data/sample/auction_pool.csv")
    config: RunnableConfig = {"configurable": {"thread_id": "restart"}}
    checkpoint = tmp_path / "checkpoints.sqlite"
    with checkpoints(checkpoint) as saver:
        graph = Workflow(StatsTool(database), saver, default_evidence()).graph
        run = graph.invoke({"run_id": "restart", "brief": BRIEF, "team": "CSK"}, config)
        assert run["__interrupt__"][0].value["gate"] == "shortlist"
    with checkpoints(checkpoint) as saver:
        graph = Workflow(StatsTool(database), saver, default_evidence()).graph
        for expected in ("bids", "outreach"):
            run = graph.invoke(Command(resume={"action": "approve"}), config)
            assert run["__interrupt__"][0].value["gate"] == expected
        run = graph.invoke(Command(resume={"action": "reject"}), config)
        assert not run.get("outreach") and run["evidence"] and run["dossiers"]["board"]
        assert render_pdf(run["dossiers"]).startswith(b"%PDF")
