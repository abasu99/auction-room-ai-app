import json
from typing import Any

import httpx
import pytest

from backend.app.rag.vector import QdrantStore


def test_qdrant_upserts_citable_points_and_scopes_queries(monkeypatch: pytest.MonkeyPatch) -> None:
    requests: list[tuple[str, str, dict[str, Any] | None]] = []

    def request(method: str, url: str, **kwargs: Any) -> httpx.Response:
        assert kwargs["headers"] == {"api-key": "test-key"}
        requests.append((method, url, kwargs["json"]))
        base = httpx.Request(method, url)
        if method == "GET":
            return httpx.Response(404, request=base)
        result = {"points": [{"payload": {"position": 0}, "score": 0.88}]}
        return httpx.Response(200, request=base, content=json.dumps({"status": "ok", "result": result}))

    monkeypatch.setattr(httpx, "request", request)
    chunks = [{"id": "handbook-p2-s1:0", "page": 2, "text": "The auction is in Goa."}]
    store = QdrantStore("http://qdrant:6333", "ipl_handbook_semantic", chunks,
                        [[1.0] * 512], api_key="test-key")
    assert store.rank([1.0] * 512, [0], limit=5) == {0: 0.88}
    upsert = requests[2][2]
    assert upsert is not None and upsert["points"][0]["payload"]["page"] == 2
    query = requests[3][2]
    assert query is not None and query["filter"]["must"] == [
        {"key": "corpus", "match": {"value": store.corpus}},
        {"key": "position", "match": {"any": [0]}},
    ]
