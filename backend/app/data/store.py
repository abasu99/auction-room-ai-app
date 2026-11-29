"""Normalized Cricsheet ingestion and reproducible phase aggregates."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[3]
PHASES = ("powerplay", "middle", "death")
MIN_BALLS = 24
CREDITED = {"bowled", "caught", "caught and bowled", "lbw", "stumped", "hit wicket"}


@contextmanager
def connect(path: Path) -> Iterator[sqlite3.Connection]:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    try:
        with db:
            yield db
    finally:
        db.close()


def matches(source: Path) -> Iterator[tuple[str, dict[str, Any]]]:
    if source.is_dir():
        for file in sorted(source.glob("*.json")):
            yield file.stem, json.loads(file.read_text())
    elif source.suffix == ".zip":
        with ZipFile(source) as archive:
            for name in sorted(archive.namelist()):
                if name.endswith(".json"):
                    yield Path(name).stem, json.loads(archive.read(name))
    else:
        yield source.stem, json.loads(source.read_text())


def phase(over: int) -> str:
    return PHASES[0 if over < 6 else 1 if over < 15 else 2]


def rate(numerator: int, denominator: int, scale: int = 1) -> float | None:
    return round(numerator * scale / denominator, 3) if denominator else None


def ingest(path: Path, source: Path, pool: Path | None = None) -> None:
    import csv

    pool = pool or ROOT / "data/auction_pool.csv"
    with connect(path) as db, pool.open(newline="") as stream:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS matches(id TEXT PRIMARY KEY, date TEXT);
        CREATE TABLE IF NOT EXISTS players(id TEXT PRIMARY KEY, name TEXT);
        CREATE TABLE IF NOT EXISTS innings(match_id TEXT, n INTEGER, team TEXT,
            PRIMARY KEY(match_id,n));
        CREATE TABLE IF NOT EXISTS deliveries(match_id TEXT, innings INTEGER,
            over_no INTEGER, ball INTEGER, phase TEXT, batter TEXT, bowler TEXT,
            bat_runs INTEGER, bowl_runs INTEGER, legal INTEGER, faced INTEGER,
            wicket INTEGER, dismissal TEXT, boundary INTEGER, total INTEGER,
            PRIMARY KEY(match_id, innings, over_no, ball));
        CREATE TABLE IF NOT EXISTS pool(player_id TEXT PRIMARY KEY,name TEXT,
            country TEXT,is_overseas INTEGER,role TEXT,batting_hand TEXT,
            bowling_style TEXT,base_price_cr REAL,age INTEGER);
        CREATE TABLE IF NOT EXISTS stats(player_id TEXT, discipline TEXT, phase TEXT,
            matchup TEXT, metrics TEXT, PRIMARY KEY(player_id,discipline,phase,matchup));
        """)
        for table in ("matches", "players", "innings", "deliveries", "pool", "stats"):
            db.execute(f"DELETE FROM {table}")
        db.executemany("INSERT INTO pool VALUES (:player_id,:name,:country,:is_overseas,"
                       ":role,:batting_hand,:bowling_style,:base_price_cr,:age)",
                       csv.DictReader(stream))
        for match_id, match in matches(source):
            info = match["info"]
            registry = info["registry"]["people"]
            db.execute("INSERT INTO matches VALUES (?,?)", (match_id, info["dates"][0]))
            db.executemany("INSERT OR IGNORE INTO players VALUES (?,?)",
                           ((pid, name) for name, pid in registry.items()))
            for index, innings in enumerate(match["innings"]):
                db.execute("INSERT INTO innings VALUES (?,?,?)", (match_id, index, innings["team"]))
                if innings.get("super_over"):
                    continue
                for over in innings["overs"]:
                    for number, delivery in enumerate(over["deliveries"]):
                        extras = delivery.get("extras", {})
                        runs = delivery["runs"]
                        wickets = delivery.get("wickets", [])
                        dismissal = next((registry[w["player_out"]] for w in wickets
                                          if w["kind"] not in {"retired hurt", "obstructing the field"}
                                          ), None)
                        db.execute("INSERT INTO deliveries VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                            match_id, index, over["over"], number, phase(over["over"]),
                            registry[delivery["batter"]], registry[delivery["bowler"]],
                            runs["batter"], runs["batter"] + extras.get("wides", 0)
                            + extras.get("noballs", 0), int(not {"wides", "noballs"} & extras.keys()),
                            int("wides" not in extras), sum(w["kind"] in CREDITED for w in wickets),
                            dismissal, int(runs["batter"] in {4, 6} and not runs.get("non_boundary")),
                            runs["total"],
                        ))
        aggregate(db)


def aggregate(db: sqlite3.Connection) -> None:
    for row in db.execute("""
      SELECT bowler, phase, SUM(legal), SUM(bowl_runs), SUM(wicket),
             SUM(legal AND total=0), SUM(boundary) FROM deliveries GROUP BY bowler,phase
    """):
        player, period, balls, runs, wickets, dots, boundaries = row
        economy = rate(runs, balls, 6)
        save(db, player, "bowling", period, "all", balls, {
            "overs": f"{balls // 6}.{balls % 6}", "runs": runs, "economy": economy,
            "wickets": wickets, "average": rate(runs, wickets),
            "strike_rate": rate(balls, wickets), "dot_pct": rate(dots, balls, 100),
            "boundary_pct": rate(boundaries, balls, 100),
            "death_economy": economy if period == "death" else None,
        })
    for row in db.execute("""
      WITH deliveries_by_style AS (
        SELECT d.*, CASE WHEN lower(p.bowling_style) LIKE '%spin%' THEN 'spin'
           WHEN lower(p.bowling_style) LIKE '%pace%' THEN 'pace' ELSE 'unknown' END AS style
        FROM deliveries d LEFT JOIN pool p ON p.player_id=d.bowler
      ), splits AS (
        SELECT *, 'all' AS matchup FROM deliveries_by_style
        UNION ALL SELECT *, style FROM deliveries_by_style WHERE style!='unknown'
      ), batting AS (
        SELECT batter,phase,matchup,SUM(faced) balls,SUM(bat_runs) runs,
          SUM(faced AND total=0) dots,SUM(boundary) boundaries FROM splits GROUP BY 1,2,3
      ), dismissals AS (
        SELECT dismissal,phase,matchup,COUNT(*) wickets FROM splits
        WHERE dismissal IS NOT NULL GROUP BY 1,2,3
      )
      SELECT batter,b.phase,b.matchup, balls,runs,dots,boundaries,COALESCE(wickets,0)
      FROM batting b LEFT JOIN dismissals d ON d.dismissal=b.batter
        AND d.phase=b.phase AND d.matchup=b.matchup
    """):
        player, period, matchup, balls, runs, dots, boundaries, wickets = row
        save(db, player, "batting", period, matchup, balls, {
            "runs": runs, "strike_rate": rate(runs, balls, 100),
            "boundary_pct": rate(boundaries, balls, 100), "dot_pct": rate(dots, balls, 100),
            "dismissal_pct": rate(wickets, balls, 100),
        })


def save(db: sqlite3.Connection, player: str, discipline: str, period: str,
         matchup: str, balls: int, metrics: dict[str, Any]) -> None:
    metrics.update(balls=balls, minimum_balls=MIN_BALLS,
                   meets_minimum=balls >= MIN_BALLS,
                   confidence=round(min(1.0, balls / (MIN_BALLS * 3)), 3))
    db.execute("INSERT INTO stats VALUES (?,?,?,?,?)",
               (player, discipline, period, matchup, json.dumps(metrics)))
