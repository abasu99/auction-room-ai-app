import json
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.api.main import create_app
from backend.app.core.models import Usage
from backend.app.rag.chat import answer_question, knowledge_index
from eval.chat_retrieval import evaluate


class ModelFixture:
    def __init__(self, citation: str, quote: str = "") -> None:
        self.citation = citation
        self.quote = quote

    def complete(self, instruction: str, data: str) -> tuple[str, Usage]:
        sources = json.loads(data)["evidence"]
        quote = self.quote or next((item["excerpt"].split(". ")[0] for item in sources
                                   if item["id"] == self.citation), "An absent passage.")
        return json.dumps({"claims": [{"text": "The auction is in Goa.",
                                       "citations": [self.citation], "quote": quote}]}), Usage()


def test_ipl_answer_returns_retrieved_citation() -> None:
    answer = answer_question("Where is the IPL 2027 auction?", knowledge_index(),
                             ModelFixture("handbook-p2-s1:0"))
    assert answer.supported and "Goa" in answer.answer
    assert answer.sources[0].page == 2
    assert answer.sources[0].url == "https://www.iplt20.com/auction/2027"
    assert answer.claims[0].citations == [answer.sources[0].id]


def test_ipl_answer_rejects_fabricated_citations_and_quotes() -> None:
    for fixture in (ModelFixture("missing:0"), ModelFixture("handbook-p2-s1:0", "An invented phrase.")):
        answer = answer_question("Where is the IPL 2027 auction?", knowledge_index(), fixture)
        assert not answer.supported and not answer.sources
    answer = answer_question("photosynthesis chlorophyll", knowledge_index(), ModelFixture("missing:0"))
    assert not answer.supported


def test_chat_corpus_paraphrases() -> None:
    hit, mrr = evaluate()
    assert hit >= 0.85 and mrr >= 0.65


def test_chat_route_validates_question_and_reports_no_evidence(tmp_path: Path) -> None:
    with TestClient(create_app(tmp_path, require_live=False)) as client:
        pdf = client.get("/knowledge/ipl-handbook.pdf")
        assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
        assert pdf.headers["content-disposition"].startswith("inline")
        assert client.post("/chat", json={"question": "    "}).status_code == 422
        response = client.post("/chat", json={"question": "photosynthesis chlorophyll"})
        assert response.status_code == 200 and response.json()["supported"] is False
