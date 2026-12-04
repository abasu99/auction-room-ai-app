"""Produce citable factual handbook sections from materialized IPL aggregates."""

import csv
import hashlib
from collections import defaultdict
from pathlib import Path
from typing import Any

from backend.app.data.store import ROOT, connect
from backend.app.history.store import URL


def venue_id(name: str) -> str:
    return hashlib.sha256(name.encode()).hexdigest()[:12]


def citation(row: dict[str, Any], category: str, key: str) -> str:
    return f"history:{category}:{row['season']}:{key}"


def show(value: Any) -> str:
    return "unavailable" if value is None else str(value)


def build_documents(path: Path, years: tuple[int, ...]) -> list[dict[str, Any]]:
    docs: list[dict[str, Any]] = []

    def add(id_: str, title: str, text: str, doc_type: str, year: int | None,
            stamp: str, **metadata: Any) -> None:
        url = metadata.pop("source_url", URL)
        docs.append({
            "id": id_, "title": title, "text": text, "doc_type": doc_type, "season": year,
            "team": None, "player_id": None, "venue": None, "source": metadata.pop("source", "Cricsheet"),
            "source_url": url, "retrieved_at": stamp, "date": stamp, "synthetic": False,
            "derived_from_stats": metadata.pop("derived_from_stats", True), **metadata,
        })

    with connect(path) as db:
        history: dict[str, list[Any]] = defaultdict(list)
        venues: dict[str, list[Any]] = defaultdict(list)
        for season in years:
            match_count, stamp = db.execute("SELECT count(*),max(retrieved_at) FROM matches WHERE season=?",
                                            (season,)).fetchone()
            if not match_count:
                continue
            metadata = {row["award"]: row for row in db.execute("SELECT * FROM awards WHERE season=?", (season,))}
            standings = db.execute("""SELECT * FROM standings WHERE season=?
                ORDER BY points DESC,won DESC,net_run_rate DESC,team""", (season,)).fetchall()
            names = dict(db.execute("SELECT id,name FROM teams WHERE season=?", (season,)))
            players = db.execute("SELECT * FROM season_stats WHERE season=?", (season,)).fetchall()
            for player in players:
                history[player["player_id"]].append(player)
            for venue in db.execute("SELECT * FROM venue_stats WHERE season=? AND venue IS NOT NULL", (season,)):
                venues[venue["venue"]].append(venue)
            winner = metadata.get("champion")
            runner = metadata.get("runner_up")
            headline = f"IPL {season} contains {match_count} recorded matches."
            if winner and runner:
                headline += f" In IPL {season}, {names.get(winner['team'], winner['team'])} won the title; " \
                            f"{names.get(runner['team'], runner['team'])} finished runner-up."
            for award, metric in (("runs_leader", "runs"), ("wickets_leader", "wickets")):
                for key, row in metadata.items():
                    if key == award or key.startswith(f"{award}_tie_"):
                        entry = next((player for player in players if player["player_id"] == row["player_id"]), None)
                        if entry:
                            headline += f" {entry['name']} led with {entry[metric]} {metric}."
            additional_sources = [dict(item) for item in db.execute("""
                SELECT DISTINCT source,source_url,retrieved_at FROM matches
                WHERE season=? AND source<>'Cricsheet' ORDER BY source_url""", (season,))]
            for key, label in (("emerging_player", "Emerging Player"), ("most_valuable_player", "Most Valuable Player")):
                award_row = metadata.get(key)
                if award_row:
                    person = next((entry["name"] for entry in players
                                   if entry["player_id"] == award_row["player_id"]), None)
                    if person:
                        headline += f" {person} won the {label} award."
                        additional_sources.append({key: award_row[key] for key in ("source", "source_url", "retrieved_at")})
            table = " ".join(f"{r['team']}: {r['played']} played, {r['won']} won, {r['lost']} lost, "
                             f"{r['no_result']} no result, {r['points']} points, NRR {show(r['net_run_rate'])}."
                             for r in standings)
            add(f"season-{season}", f"IPL {season} season and standings", headline + " League table. " + table,
                "season", season, stamp, additional_sources=additional_sources)
            for row in standings:
                team = row["team"]
                squad = db.execute("""SELECT p.name, count(DISTINCT s.match_id) games
                  FROM squads s JOIN players p ON p.id=s.player_id AND p.season=s.season
                  WHERE s.season=? AND s.team=? GROUP BY p.id ORDER BY games DESC,p.name""", (season, team)).fetchall()
                record = f"{names.get(team, team)} ({team}) played {row['played']} league matches in {season}, " \
                         f"won {row['won']} and lost {row['lost']}, with {row['no_result']} no results. " \
                         f"They earned {row['points']} points and recorded NRR {show(row['net_run_rate'])}. "
                team_splits = db.execute("""SELECT AVG(CASE WHEN i.number=1 THEN scores.runs END) first_avg,
                      AVG(CASE WHEN i.number=2 THEN scores.runs END) second_avg
                      FROM innings i JOIN (
                        SELECT match_id,innings,sum(total) runs FROM deliveries GROUP BY match_id,innings
                      ) scores ON scores.match_id=i.match_id AND scores.innings=i.number
                      WHERE i.season=? AND i.team=? AND i.super_over=0""", (season, team)).fetchone()
                if team_splits["first_avg"] is not None and team_splits["second_avg"] is not None:
                    record += (f"Average delivery runs batting first {team_splits['first_avg']:.1f}; "
                               f"batting second {team_splits['second_avg']:.1f}. ")
                record += "Recorded match squads: " + ", ".join(item["name"] for item in squad) + "."
                add(f"team-{season}-{team}", f"{names.get(team, team)} in IPL {season}",
                    record, "team-season", season, stamp, team=team)
        for pid, records in sorted(history.items(), key=lambda item: item[1][-1]["name"].casefold()):
            name = records[-1]["name"]
            lines = []
            for row in records:
                evidence = db.execute("""SELECT discipline,phase,rate,balls FROM phase_stats
                    WHERE player_id=? AND season=? AND split='all' AND meets_minimum=1
                    ORDER BY phase,discipline""", (pid, row["season"])).fetchall()
                sample = " ".join(
                    f"{phase['phase'].title()} {'economy' if phase['discipline']=='bowling' else 'strike rate'} "
                    f"{show(phase['rate'])} ({phase['balls']} balls)." for phase in evidence
                )
                lines.append(f"In {row['season']}, {name} played {row['matches']} matches, scored {row['runs']} "
                             f"runs at strike rate {show(row['batting_strike_rate'])}, and took {row['wickets']} "
                             f"wickets at economy {show(row['economy'])}. {sample}")
            add(f"player-{pid}", f"{name} across IPL seasons", " ".join(lines), "player", None,
                max(row["retrieved_at"] for row in records), player_id=pid,
                seasons=[row["season"] for row in records])
        for venue, records in sorted(venues.items()):
            lines = [f"In IPL {r['season']}, average first innings score {show(r['first_innings_avg'])}, "
                     f"second innings score {show(r['second_innings_avg'])}, chasing wins "
                     f"{show(r['chasing_win_pct'])} percent, boundary rate {show(r['boundary_pct'])} percent. "
                     f"Pace economy {show(r['pace_economy'])}; spin economy {show(r['spin_economy'])}."
                     for r in records]
            add(f"venue-{venue_id(venue)}", f"{venue} across IPL seasons", " ".join(lines),
                "venue", None, max(r["retrieved_at"] for r in records), venue=venue,
                seasons=[r["season"] for r in records])
        with (ROOT / "data/auction_pool.csv").open(newline="") as stream:
            auction_names = {row["player_id"]: row["name"] for row in csv.DictReader(stream)}
        for row in db.execute("SELECT * FROM auctions WHERE result='sold' ORDER BY season,price_cr DESC"):
            if row["season"] not in years:
                continue
            prior = history.get(row["player_id"], [])
            player = prior[-1]["name"] if prior else auction_names.get(row["player_id"], row["player_id"])
            last = next((p for p in reversed(prior) if p["season"] < row["season"]), None)
            text = f"{player} was sold to {row['team']} for Rs {row['price_cr']} crore at the IPL {row['season']} auction."
            if last:
                text += f" In IPL {last['season']} they scored {last['runs']} runs and took {last['wickets']} wickets."
            add(f"sale-{row['season']}-{row['player_id']}", f"{player} IPL {row['season']} auction price", text,
                "auction", row["season"], row["retrieved_at"], team=row["team"], player_id=row["player_id"],
                source=row["source"], source_url=row["source_url"], derived_from_stats=bool(last),
                related=[f"season-{row['season']}", f"player-{row['player_id']}"])
    return docs
