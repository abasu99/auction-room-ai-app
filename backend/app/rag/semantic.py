"""Semantic retrieval for the small, versioned IPL knowledge corpus."""

import math
import os

import httpx

from backend.app.core.llm import retry
from backend.app.core.models import Usage


def embed(texts: list[str]) -> tuple[list[list[float]], Usage]:
    def send() -> httpx.Response:
        response = httpx.post(
            "https://api.openai.com/v1/embeddings",
            headers={"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}"},
            json={"model": "text-embedding-3-small", "input": texts, "dimensions": 512},
            timeout=6,
        )
        response.raise_for_status()
        return response

    payload = retry(send).json()
    vectors = sorted(payload["data"], key=lambda row: row["index"])
    if [row["index"] for row in vectors] != list(range(len(texts))):
        raise ValueError("Embedding response did not match the request")
    embeddings = [row["embedding"] for row in vectors]
    if any(len(vector) != 512 or not all(math.isfinite(value) for value in vector)
           for vector in embeddings):
        raise ValueError("Invalid embedding vector")
    tokens = int(payload["usage"]["prompt_tokens"])
    price = float(os.getenv("EMBEDDING_USD_PER_M", "0.02"))
    return embeddings, Usage(input_tokens=tokens, cost_usd=tokens * price / 1_000_000)
