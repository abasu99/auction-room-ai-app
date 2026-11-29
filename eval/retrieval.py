import json
from pathlib import Path

from backend.app.data.store import ROOT
from backend.app.rag.index import EvidenceIndex


def evaluate(index: EvidenceIndex, path: Path = ROOT / "eval/retrieval.json") -> dict[str, float]:
    queries = json.loads(path.read_text())
    ranks = []
    for query in queries:
        results = index.retrieve(query["query"], limit=5)
        ranks.append(next((i for i, chunk in enumerate(results, 1)
                           if chunk["id"] in query["expected"]), 0))
    return {"queries": len(ranks), "hit@5": sum(rank > 0 for rank in ranks) / len(ranks),
            "MRR@5": sum(1 / rank for rank in ranks if rank) / len(ranks)}


if __name__ == "__main__":
    print(evaluate(EvidenceIndex.load(ROOT / "data/docs/scouting.jsonl")))
