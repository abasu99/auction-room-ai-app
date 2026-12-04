"""Evidence index with local hashed embeddings, BM25 and fused retrieval."""

import hashlib
import json
import math
import logging
import re
from collections import Counter
from pathlib import Path
from typing import Any

import httpx

from backend.app.rag.vector import QdrantStore
from backend.app.tools.scouting import StatsTool
from backend.app.core.models import PlayerProfile
from backend.app.data.store import connect


def tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def embedding(words: list[str]) -> Counter[int]:
    return Counter(int.from_bytes(hashlib.blake2b(word.encode(), digest_size=2).digest())
                   for word in words)


def cosine(a: Counter[int], b: Counter[int]) -> float:
    denominator = math.sqrt(sum(x * x for x in a.values()) * sum(x * x for x in b.values()))
    return sum(count * b[key] for key, count in a.items()) / denominator if denominator else 0


def generate(stats: StatsTool) -> list[dict[str, Any]]:
    docs = []
    with connect(stats.path) as db:
        latest = db.execute("SELECT MAX(date) FROM matches").fetchone()[0]
    for player in stats.pool(PlayerProfile()):
        for row in stats.stats(player.player_id):
            if row["matchup"] != "all" or not row["meets_minimum"]:
                continue
            metric = (f"economy {row['economy']} runs per over, {row['wickets']} credited wickets"
                      if row["discipline"] == "bowling" else
                      f"strike rate {row['strike_rate']}, {row['runs']} runs")
            docs.append({
                "id": row["id"].replace("stat:", "doc:"),
                "player_id": player.player_id, "role": player.role,
                "doc_type": "statistical scouting profile", "synthetic": True,
                "date": latest, "source": row["id"],
                "text": f"{player.name} {row['phase']} {row['discipline']} sample: "
                        f"{metric} across {row['balls']} balls.",
            })
    return docs


class EvidenceIndex:
    def __init__(self, documents: list[dict[str, Any]], chunk_words: int = 100) -> None:
        self.chunks: list[dict[str, Any]] = []
        self.vector_store: QdrantStore | None = None
        for doc in documents:
            words = doc["text"].split()
            for start in range(0, len(words), chunk_words):
                self.chunks.append({
                    **doc, "id": f"{doc['id']}:{start // chunk_words}",
                    "text": " ".join(words[start:start + chunk_words]),
                })
        terms = [tokens(f"{chunk.get('title', '')} {chunk['text']}"
                        if chunk.get("derived_from_stats") else chunk["text"])
                 for chunk in self.chunks]
        self.counts = [Counter(words) for words in terms]
        self.vectors = [embedding(words) for words in terms]
        self.frequency = Counter(word for item in self.counts for word in item)
        self.length = sum(map(lambda item: sum(item.values()), self.counts)) / max(1, len(self.chunks))

    def persist_vectors(self, url: str, collection: str, api_key: str = "") -> None:
        if self.chunks:
            self.vector_store = QdrantStore(url, collection, self.chunks, self.vectors, api_key=api_key)

    @classmethod
    def load(cls, path: Path) -> "EvidenceIndex":
        return cls([json.loads(line) for line in path.read_text().splitlines() if line.strip()])

    def retrieve(self, query: str, player_id: str | None = None, role: str | None = None,
                 limit: int = 4, *, season: int | None = None, team: str | None = None,
                 doc_type: str | None = None, venue: str | None = None,
                 recent: bool = False) -> list[dict[str, Any]]:
        words = tokens(query)
        query_vector = embedding(words)
        lexical, vector = {}, {}
        for index, chunk in enumerate(self.chunks):
            if any(value is not None and chunk.get(key) != value for key, value in
                   (("player_id", player_id), ("role", role), ("team", team),
                    ("doc_type", doc_type), ("venue", venue))):
                continue
            if season is not None and chunk.get("season") != season and season not in chunk.get("seasons", []):
                continue
            counts = self.counts[index]
            length_factor = 1.2 * (0.25 + 0.75 * sum(counts.values()) / max(1, self.length))
            lexical[index] = sum(
                math.log1p((len(self.chunks) - self.frequency[word] + 0.5)
                           / (self.frequency[word] + 0.5))
                * counts[word] * 2.2 / (counts[word] + length_factor)
                for word in set(words)
            )
            vector[index] = cosine(query_vector, self.vectors[index])
        if self.vector_store and lexical:
            try:
                vector = self.vector_store.rank(query_vector, list(lexical))
            except (httpx.HTTPError, ValueError, TypeError, KeyError):
                logging.getLogger("auctionforge").warning("Qdrant unavailable; used local vectors")
        fused: dict[int, float] = {}
        for scores in (lexical, vector):
            for rank, index in enumerate(sorted(scores, key=lambda i: -scores[i])[:30]):
                if scores[index] > 0:
                    fused[index] = fused.get(index, 0) + 1 / (30 + rank)
        # Reorder the fused candidate set with query-term coverage and fused rank.
        latest = {i: max(self.chunks[i].get("seasons", []) or [self.chunks[i].get("season") or 0])
                  for i in fused}
        newest = max(latest.values(), default=0)
        ranked = sorted(fused, key=lambda i: (
            -sum(word in self.counts[i] for word in set(words)), -fused[i] + (0.003 * min(5, newest - latest[i]) if recent else 0),
            self.chunks[i]["id"],
        ))
        return [self.chunks[i] for i in ranked[:limit]]
