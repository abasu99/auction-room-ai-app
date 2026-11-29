"""Optional persistent pgvector ranking for the Compose deployment."""

import hashlib
import json
from collections.abc import Sequence
from typing import Any

import psycopg

DIMENSIONS = 512


def vector_literal(vector: dict[int, int]) -> str:
    dense = [0] * DIMENSIONS
    for key, value in vector.items():
        dense[key % DIMENSIONS] += value
    return json.dumps(dense)


class PgVectorStore:
    def __init__(self, url: str, chunks: list[dict[str, Any]],
                 vectors: Sequence[dict[int, int]]) -> None:
        self.url = url
        fingerprint = json.dumps(chunks, sort_keys=True).encode()
        self.corpus = hashlib.sha256(fingerprint).hexdigest()
        with psycopg.connect(url, connect_timeout=5) as db:
            db.execute("CREATE EXTENSION IF NOT EXISTS vector")
            db.execute(f"""
                CREATE TABLE IF NOT EXISTS scouting_vectors(
                    corpus TEXT, position INTEGER, embedding vector({DIMENSIONS}),
                    PRIMARY KEY(corpus,position)
                )
            """)
            with db.cursor() as cursor:
                cursor.executemany(
                    "INSERT INTO scouting_vectors VALUES (%s,%s,%s::vector) ON CONFLICT DO NOTHING",
                    [(self.corpus, index, vector_literal(vector))
                     for index, vector in enumerate(vectors)],
                )

    def rank(self, query: dict[int, int], positions: list[int]) -> dict[int, float]:
        if not query or not positions:
            return {}
        with psycopg.connect(self.url, connect_timeout=3, options="-c statement_timeout=3000") as db:
            rows = db.execute("""
                SELECT position, 1 - (embedding <=> %s::vector) AS similarity
                FROM scouting_vectors WHERE corpus=%s AND position=ANY(%s)
                ORDER BY similarity DESC NULLS LAST LIMIT 30
            """, (vector_literal(query), self.corpus, positions)).fetchall()
        return {position: similarity for position, similarity in rows if similarity}
