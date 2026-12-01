import tempfile
from pathlib import Path

from langgraph.types import Command

from backend.app.data.store import ROOT, ingest
from backend.app.graph.workflow import Workflow, checkpoints, default_evidence
from backend.app.tools.scouting import StatsTool
from eval.retrieval import evaluate

CASES = [
    ("Indian seamer", "death", 4, "bowler", False),
    ("Indian seamer", "death", 2, "bowler", False),
    ("Indian bowler", "powerplay", 4, "bowler", False),
    ("Indian spinner", "middle", 3, "bowler", False),
    ("overseas seamer", "powerplay", 3, "bowler", True),
    ("overseas bowler", "death", 3, "bowler", True),
    ("Indian batter", "middle", 3, "batter", False),
    ("Indian left-handed batter", "powerplay", 3, "batter", False),
    ("left-handed overseas batter", "powerplay", 3, "batter", True),
    ("Indian batter", "death", 3, "batter", False),
    ("Indian keeper", "middle", 4, "keeper", False),
    ("overseas keeper", "death", 4, "keeper", True),
    ("overseas all-rounder", "middle", 3, "all-rounder", True),
    ("Indian all-rounder", "middle", 3, "all-rounder", False),
    ("Indian seamer", "death", 0.1, "bowler", False),
    ("overseas spinner", "middle", 0.1, "bowler", True),
]


def run() -> None:
    evidence = default_evidence()
    metrics = evaluate(evidence)
    rows = []
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        database = root / "stats.sqlite"
        ingest(database, ROOT / "data/sample", ROOT / "data/sample/auction_pool.csv")
        with checkpoints(root / "checkpoint.sqlite") as saver:
            graph = Workflow(StatsTool(database), saver, evidence).graph
            for i, (target, phase, cap, role, overseas) in enumerate(CASES):
                brief = f"Find an {target} for the {phase} under Rs {cap} Cr."
                run_id = f"eval-{i}"
                config = {"configurable": {"thread_id": run_id}}
                result = graph.invoke({"run_id": run_id, "brief": brief, "team": "CSK"}, config)
                assert result["__interrupt__"][0].value["gate"] == "shortlist", brief
                assert result["profile"]["role"] == role and result["profile"]["phase"] == phase
                assert result["profile"]["overseas"] == overseas
                assert result["profile"]["budget_cap_cr"] == cap
                players = result["shortlist"]
                assert bool(players) == (cap >= 1), brief
                for player in players:
                    assert player["role"] == role and player["is_overseas"] == overseas
                    assert player["base_price_cr"] <= cap
                    if "left-handed" in target:
                        assert player["batting_hand"] == "left"
                    ids = {row["id"] for row in player["stats"]}
                    assert player["claims"] and all(c["citation"] in ids for c in player["claims"])
                    assert all(chunk["player_id"] == player["player_id"] and chunk["source"] in ids
                               for chunk in player["evidence"])
                result = graph.invoke(Command(resume={"action": "approve"}), config)
                for bid in result["bid_plan"]:
                    assert bid["base_price_cr"] <= bid["ceiling_cr"] <= min(cap, 5)
                rows.append(f"| {brief} | {len(players)} | Pass |")
    assert metrics["hit@5"] >= 0.9 and metrics["MRR@5"] >= 0.8
    report = "\n".join([
        "# AuctionForge evaluation", "",
        f"**{len(rows)}/{len(CASES)} briefs passed.**", "",
        f"Retrieval used {metrics['queries']:.0f} labelled offline queries. "
        f"Hit@5 **{metrics['hit@5']:.3f}**, MRR@5 **{metrics['MRR@5']:.3f}**.", "",
        "Queries contain player names and phase or discipline vocabulary from the corpus.", "",
        "| Brief | Shortlist size | Result |", "| --- | ---: | --- |", *rows, "",
    ])
    target_file = ROOT / "eval/REPORT.md"
    target_file.write_text(report)
    print(report)


if __name__ == "__main__":
    run()
