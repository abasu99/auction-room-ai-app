import json

from backend.app.data.store import ROOT
from backend.app.rag.index import generate
from backend.app.tools.scouting import StatsTool

if __name__ == "__main__":
    documents = generate(StatsTool(ROOT / "var/stats.sqlite"))
    (ROOT / "data/docs/scouting.jsonl").write_text(
        "".join(json.dumps(doc) + "\n" for doc in documents)
    )
