"""Persistent Qdrant vector search for scoped, versioned document corpora."""

import hashlib
import json
from collections.abc import Sequence
from typing import Any
from uuid import NAMESPACE_URL, uuid5

import httpx

from backend.app.core.llm import retry

DIMENSIONS = 512
Vector = dict[int, int] | Sequence[float]


def dense_vector(vector: Vector) -> list[float]:
    if not isinstance(vector, dict):
        return list(vector)
    dense = [0.0] * DIMENSIONS
    for key, value in vector.items():
        dense[key % DIMENSIONS] += value
    return dense


class QdrantStore:
    def __init__(self, url: str, collection: str, chunks: list[dict[str, Any]],
                 vectors: Sequence[Vector], *, api_key: str = "") -> None:
        self.url = url.rstrip("/")
        self.collection = collection
        self.headers = {"api-key": api_key} if api_key else {}
        self.path = f"/collections/{collection}"
        fingerprint = json.dumps(chunks, sort_keys=True).encode()
        self.corpus = hashlib.sha256(fingerprint).hexdigest()
        if len(chunks) != len(vectors):
            raise ValueError("Qdrant received an incomplete vector batch")

        existing = self.request("GET", self.path, allow_missing=True)
        if existing is None:
            self.request("PUT", self.path, {"vectors": {"size": DIMENSIONS, "distance": "Cosine"}})
        for start in range(0, len(chunks), 100):
            points = [{
                "id": str(uuid5(NAMESPACE_URL, f"{collection}/{self.corpus}/{position}")),
                "vector": dense_vector(vectors[position]),
                "payload": chunks[position] | {"corpus": self.corpus, "position": position},
            } for position in range(start, min(start + 100, len(chunks)))]
            self.request("PUT", f"{self.path}/points?wait=true", {"points": points})

    def request(self, method: str, path: str, body: dict[str, Any] | None = None, *,
                allow_missing: bool = False) -> dict[str, Any] | None:
        def send() -> httpx.Response:
            response = httpx.request(method, self.url + path, headers=self.headers, json=body, timeout=5)
            if response.status_code != 404 or not allow_missing:
                response.raise_for_status()
            return response

        response = retry(send)
        if response.status_code == 404 and allow_missing:
            return None
        payload = response.json()
        if not isinstance(payload, dict) or payload.get("status") != "ok":
            raise ValueError("Unexpected Qdrant response")
        return payload

    def rank(self, query: Vector, positions: list[int], limit: int = 30) -> dict[int, float]:
        if not query or not positions:
            return {}
        payload = self.request("POST", f"{self.path}/points/query", {
            "query": dense_vector(query),
            "filter": {"must": [
                {"key": "corpus", "match": {"value": self.corpus}},
                {"key": "position", "match": {"any": positions}},
            ]},
            "limit": min(limit, len(positions)),
            "with_payload": ["position"],
        })
        if payload is None:
            return {}
        return {int(row["payload"]["position"]): float(row["score"])
                for row in payload["result"]["points"]}
