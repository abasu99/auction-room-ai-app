from backend.app.data.store import ROOT
from backend.app.rag.index import EvidenceIndex
from eval.retrieval import evaluate


def test_labelled_retrieval_and_metadata_filters() -> None:
    index = EvidenceIndex.load(ROOT / "data/docs/scouting.jsonl")
    metrics = evaluate(index)
    assert metrics["queries"] >= 20
    assert metrics["hit@5"] >= 0.9 and metrics["MRR@5"] >= 0.8
    assert not index.retrieve("death", player_id="missing")
    assert all(chunk["synthetic"] for chunk in index.retrieve("death", role="bowler"))
