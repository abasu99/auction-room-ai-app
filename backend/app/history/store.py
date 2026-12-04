"""Canonical historical IPL dataset, independent of the live auction database."""

import hashlib
import json
import logging
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from backend.app.data.store import ROOT, connect, matches

URL = "https://cricsheet.org/downloads/ipl_json.zip"
PROVENANCE = "source TEXT, source_url TEXT, retrieved_at TEXT, season INTEGER, synthetic INTEGER"
HISTORY = ROOT / "var/handbook.sqlite"
TEAM_CODES = dict(zip(
    ("Chennai Super Kings", "Delhi Capitals", "Gujarat Titans", "Kolkata Knight Riders",
     "Lucknow Super Giants", "Mumbai Indians", "Punjab Kings", "Rajasthan Royals",
     "Royal Challengers Bangalore", "Royal Challengers Bengaluru", "Sunrisers Hyderabad"),
    ("CSK", "DC", "GT", "KKR", "LSG", "MI", "PBKS", "RR", "RCB", "RCB", "SRH"),
    strict=True,
))
CREDITED = {"bowled", "caught", "caught and bowled", "lbw", "stumped", "hit wicket"}


def seasons() -> tuple[int, ...]:
    value = os.getenv("HANDBOOK_SEASONS", "").strip()
    if not value:
        now = datetime.now(UTC)
        last = now.year if now.month >= 7 else now.year - 1
        return tuple(range(last - 4, last + 1))
    if "-" in value:
        first, last = map(int, value.split("-", 1))
        result = tuple(range(first, last + 1))
    else:
        result = tuple(sorted(set(map(int, value.split(",")))))
    if not result or result[0] < 2008 or result[-1] > 2100:
        raise ValueError("HANDBOOK_SEASONS must contain valid IPL seasons")
    return result


def code(name: str | None) -> str | None:
    return TEAM_CODES.get(name, name) if name else None


def setup(db: Any) -> None:
    db.executescript(f"""
    CREATE TABLE IF NOT EXISTS matches (
      id TEXT PRIMARY KEY, date TEXT, venue TEXT, city TEXT, home TEXT, away TEXT,
      toss_winner TEXT, toss_decision TEXT, winner TEXT, result TEXT, margin TEXT,
      player_of_match TEXT, stage TEXT, officials TEXT, method TEXT, impact TEXT,
      scheduled_overs INTEGER, revision TEXT, {PROVENANCE});
    CREATE TABLE IF NOT EXISTS innings (
      match_id TEXT, number INTEGER, team TEXT, super_over INTEGER, target_runs INTEGER,
      target_overs REAL, penalty_before INTEGER, penalty_after INTEGER, {PROVENANCE},
      PRIMARY KEY(match_id,number));
    CREATE TABLE IF NOT EXISTS deliveries (
      match_id TEXT, innings INTEGER, over_no INTEGER, ball INTEGER, batter TEXT, bowler TEXT,
      non_striker TEXT, bat_runs INTEGER, extras_runs INTEGER, total INTEGER, extras TEXT,
      wickets TEXT, legal INTEGER, faced INTEGER, boundary INTEGER, conceded INTEGER,
      {PROVENANCE}, PRIMARY KEY(match_id,innings,over_no,ball));
    CREATE TABLE IF NOT EXISTS players (
      id TEXT, name TEXT, role TEXT, country TEXT, bowling_type TEXT, batting_hand TEXT,
      {PROVENANCE}, PRIMARY KEY(id,season));
    CREATE TABLE IF NOT EXISTS player_aliases (
      player_id TEXT, alias TEXT, {PROVENANCE}, PRIMARY KEY(player_id,alias,season));
    CREATE TABLE IF NOT EXISTS teams (id TEXT, name TEXT, {PROVENANCE}, PRIMARY KEY(id,season));
    CREATE TABLE IF NOT EXISTS squads (
      match_id TEXT, team TEXT, player_id TEXT, role TEXT, country TEXT, overseas INTEGER,
      {PROVENANCE}, PRIMARY KEY(match_id,team,player_id));
    CREATE TABLE IF NOT EXISTS awards (
      award TEXT, player_id TEXT, team TEXT, {PROVENANCE}, PRIMARY KEY(season,award));
    CREATE TABLE IF NOT EXISTS auctions (
      player_id TEXT, team TEXT, result TEXT, price_cr REAL, {PROVENANCE},
      PRIMARY KEY(season,player_id,result));
    CREATE TABLE IF NOT EXISTS retentions (
      player_id TEXT, team TEXT, action TEXT, from_team TEXT, {PROVENANCE},
      PRIMARY KEY(season,player_id,team,action));
    CREATE INDEX IF NOT EXISTS history_ball_season ON deliveries(season);
    CREATE INDEX IF NOT EXISTS history_squad_player ON squads(player_id,season);
    """)


def ingest_history(path: Path, source: Path, years: tuple[int, ...] | None = None) -> dict[int, int]:
    selected = set(years or seasons())
    stamp = datetime.fromtimestamp(source.stat().st_mtime, UTC).date().isoformat()
    if provenance := source.with_suffix(source.suffix + ".source.json"):
        if provenance.is_file():
            stamp = json.loads(provenance.read_text())["retrieved_at"]
    counts: dict[int, int] = dict.fromkeys(sorted(selected), 0)
    with connect(path) as db:
        setup(db)
        for match_id, match in matches(source):
            info = match["info"]
            season = int(str(info["season"]).split("/")[0])
            if season not in selected:
                continue
            counts[season] += 1
            revision = hashlib.sha256(("v2:" + json.dumps(match, sort_keys=True)).encode()).hexdigest()
            existing = db.execute("SELECT revision FROM matches WHERE id=?", (match_id,)).fetchone()
            if existing and existing[0] == revision:
                continue
            with db:
                insert_match(db, match_id, match, season, stamp, revision)
    logging.getLogger(__name__).info("Cricsheet match counts: %s", counts)
    return counts


def insert_match(db: Any, match_id: str, match: dict[str, Any], season: int,
                 stamp: str, revision: str) -> None:
    info = match["info"]
    registry = info["registry"]["people"]
    src = ("Cricsheet", URL, stamp, season, 0)
    outcome = info["outcome"]
    teams = info["teams"]
    innings = match.get("innings", [])
    impact = [event for inning in innings for over in inning.get("overs", [])
              for delivery in over["deliveries"]
              for entries in delivery.get("replacements", {}).values() for event in entries
              if "impact" in str(event.get("reason", "")).lower()]
    for table in ("innings", "deliveries", "squads"):
        db.execute(f"DELETE FROM {table} WHERE match_id=?", (match_id,))
    db.execute("INSERT OR REPLACE INTO matches VALUES (" + ",".join("?" * 23) + ")", (
        match_id, info["dates"][0], info.get("venue"), info.get("city"), *map(code, teams),
        code(info["toss"]["winner"]), info["toss"]["decision"], code(outcome.get("winner") or outcome.get("eliminator")),
        outcome.get("result", "win" if outcome.get("winner") else "unknown"),
        json.dumps(outcome.get("by")), json.dumps([registry.get(n) for n in info.get("player_of_match", [])]),
        info.get("event", {}).get("stage", "League"), json.dumps(info.get("officials", {})),
        outcome.get("method"), json.dumps(impact) if impact else None, info.get("overs", 20), revision, *src,
    ))
    for team, names in info.get("players", {}).items():
        db.execute("INSERT OR IGNORE INTO teams VALUES (?,?,?,?,?,?,?)", (code(team), team, *src))
        for name in names:
            pid = registry[name]
            db.execute("INSERT OR IGNORE INTO players VALUES (?,?,NULL,NULL,NULL,NULL,?,?,?,?,?)",
                       (pid, name, *src))
            db.execute("INSERT INTO squads VALUES (?,?,?,NULL,NULL,NULL,?,?,?,?,?)",
                       (match_id, code(team), pid, *src))
    for name, pid in registry.items():
        db.execute("INSERT OR IGNORE INTO player_aliases VALUES (?,?,?,?,?,?,?)", (pid, name, *src))
    for n, inning in enumerate(innings, 1):
        target, penalties = inning.get("target", {}), inning.get("penalty_runs", {})
        db.execute("INSERT INTO innings VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            match_id, n, code(inning["team"]), int(inning.get("super_over", False)),
            target.get("runs"), target.get("overs"), penalties.get("pre", 0), penalties.get("post", 0), *src,
        ))
        for over in inning.get("overs", []):
            for ball, delivery in enumerate(over["deliveries"], 1):
                extras, runs = delivery.get("extras", {}), delivery["runs"]
                wickets = [
                    {"player_id": registry[w["player_out"]], "kind": w["kind"],
                     "fielders": [registry.get(f.get("name")) for f in w.get("fielders", [])]}
                    for w in delivery.get("wickets", [])
                ]
                db.execute("INSERT INTO deliveries VALUES (" + ",".join("?" * 21) + ")", (
                    match_id, n, over["over"], ball, registry[delivery["batter"]],
                    registry[delivery["bowler"]], registry[delivery["non_striker"]], runs["batter"],
                    runs["extras"], runs["total"], json.dumps(extras), json.dumps(wickets),
                    int(not ({"wides", "noballs"} & extras.keys())), int("wides" not in extras),
                    int(runs["batter"] in (4, 6) and not runs.get("non_boundary", False)),
                    runs["batter"] + extras.get("wides", 0) + extras.get("noballs", 0), *src,
                ))
