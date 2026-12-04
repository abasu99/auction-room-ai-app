"""Validate sourced records that are unavailable in ball-by-ball files."""

import csv
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from backend.app.data.store import ROOT, connect
from backend.app.history.store import TEAM_CODES

DATA = ROOT / "data/history"
SPECS = {
    "auctions": ("player_id", "team", "result", "price_cr"),
    "retentions": ("player_id", "team", "action", "from_team"),
    "awards": ("award", "player_id", "team"),
    "player_metadata": ("player_id", "role", "country", "overseas", "bowling_type", "batting_hand"),
    "no_ball_matches": ("id", "date", "venue", "city", "home", "away",
                        "toss_winner", "toss_decision", "scheduled_overs"),
}
PROVENANCE_FIELDS = ("source", "source_url", "retrieved_at", "season", "synthetic")


def rows(directory: Path, table: str) -> Iterator[dict[str, Any]]:
    path = directory / f"{table}.csv"
    if not path.is_file():
        return
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        required = {*SPECS[table], *PROVENANCE_FIELDS}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError(f"{path.name}: missing fields {sorted(required - set(reader.fieldnames or []))}")
        for number, record in enumerate(reader, 2):
            try:
                row = {key: (record.get(key) or "").strip() or None for key in required}
                parsed = urlsplit(row["source_url"] or "")
                if not row["source"] or parsed.scheme != "https" or not parsed.hostname or row["synthetic"] != "0":
                    raise ValueError("requires a named HTTPS source and synthetic=0")
                date.fromisoformat(row["retrieved_at"] or "")
                season = int(row["season"] or "")
                if not 2008 <= season <= 2100:
                    raise ValueError("invalid season")
                for column in ("team", "from_team", "home", "away", "toss_winner"):
                    if row.get(column) and row[column] not in TEAM_CODES.values():
                        raise ValueError(f"unknown team in {column}")
                if table == "no_ball_matches":
                    date.fromisoformat(row["date"] or "")
                    if not all(row[key] for key in ("id", "home", "away", "venue")) or row["home"] == row["away"]:
                        raise ValueError("invalid match")
                elif table == "auctions":
                    if not row["player_id"] or row["result"] not in {"sold", "unsold", "reserve"}:
                        raise ValueError("invalid auction result")
                    if row["price_cr"]:
                        price = float(row["price_cr"])
                        if not 0 < price <= 1000:
                            raise ValueError("invalid price")
                elif table == "retentions":
                    if not row["player_id"] or not row["team"] or row["action"] not in {"retained", "released", "traded"}:
                        raise ValueError("invalid roster action")
                elif table == "player_metadata":
                    if not row["player_id"] or row["overseas"] not in (None, "0", "1"):
                        raise ValueError("invalid player or overseas flag")
                    if row["bowling_type"] not in (None, "pace", "spin") or row["batting_hand"] not in (
                        None, "left", "right",
                    ):
                        raise ValueError("invalid playing style")
                elif not row["award"] or not (row["player_id"] or row["team"]):
                    raise ValueError("invalid award")
            except (ValueError, TypeError) as exc:
                raise ValueError(f"{path.name}:{number}: {exc}") from exc
            yield row


def load_supplements(path: Path, directory: Path = DATA, years: tuple[int, ...] | None = None) -> None:
    with connect(path) as db:
        for table, columns in SPECS.items():
            for row in rows(directory, table):
                if years and int(row["season"]) not in {*years, max(years) + 1}:
                    continue
                provenance = tuple(row[key] for key in PROVENANCE_FIELDS)
                if table == "no_ball_matches":
                    if db.execute("""SELECT 1 FROM matches WHERE season=? AND date=?
                      AND ((home=? AND away=?) OR (home=? AND away=?))""",
                        (row["season"], row["date"], row["home"], row["away"],
                         row["away"], row["home"])).fetchone():
                        continue
                    db.execute("""INSERT INTO matches(id,date,venue,city,home,away,toss_winner,toss_decision,
                      scheduled_overs,result,stage,source,source_url,retrieved_at,season,synthetic)
                      VALUES (?,?,?,?,?,?,?,?,?,'no result','League',?,?,?,?,?)""",
                               (*[row[key] for key in columns], *provenance))
                elif table == "player_metadata":
                    db.execute("""UPDATE players SET role=?,country=?,bowling_type=?,batting_hand=?
                                   WHERE id=? AND season=?""", (
                        row["role"], row["country"], row["bowling_type"], row["batting_hand"],
                        row["player_id"], row["season"],
                    ))
                    db.execute("""UPDATE squads SET role=?,country=?,overseas=?
                                   WHERE player_id=? AND season=?""",
                               (row["role"], row["country"], row["overseas"], row["player_id"], row["season"]))
                    db.execute("""CREATE TABLE IF NOT EXISTS player_metadata (
                      player_id TEXT, role TEXT, country TEXT, overseas INTEGER,
                      bowling_type TEXT, batting_hand TEXT, source TEXT, source_url TEXT,
                      retrieved_at TEXT, season INTEGER, synthetic INTEGER,
                      PRIMARY KEY(player_id,season))""")
                    db.execute("INSERT OR REPLACE INTO player_metadata VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                               (*[row[key] for key in columns], *provenance))
                else:
                    placeholders = ",".join("?" for _ in (*columns, *PROVENANCE_FIELDS))
                    db.execute(f"INSERT OR REPLACE INTO {table} VALUES ({placeholders})",
                               (*[row[key] for key in columns], *provenance))


def load_reserves(path: Path, pool: Path = ROOT / "data/auction_pool.csv") -> None:
    with connect(path) as db, pool.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            if row.get("auction_season") != "2026" or not (row.get("source_url") or "").startswith("https://"):
                continue
            db.execute("INSERT OR IGNORE INTO auctions VALUES (?,NULL,'reserve',?,'IPL',?,?,2026,0)",
                       (row["player_id"], float(row["base_price_cr"]), row["source_url"], "2026-11-29"))
