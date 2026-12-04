"""Reconcile historical IPL records against raw deliveries."""

import argparse
import csv
from pathlib import Path

from backend.app.data.store import connect
from backend.app.history.store import CREDITED, HISTORY, ROOT, seasons


def validate(path: Path, years: tuple[int, ...]) -> tuple[str, bool]:
    lines = ["# IPL handbook data validation", ""]
    errors = []
    credited = ",".join(f"'{kind}'" for kind in sorted(CREDITED))
    with connect(path) as db:
        for season in years:
            season_args = (season,)
            matches = db.execute("SELECT * FROM matches WHERE season=?", season_args).fetchall()
            if not matches:
                errors.append(f"{season}: no match data")
                continue
            teams = {row[which] for row in matches for which in ("home", "away")}
            if len(teams) != 10:
                errors.append(f"{season}: found {len(teams)} teams")
            lines.append(f"## {season}")
            lines.append(f"{len(matches)} total matches · {len(teams)} teams.")
            if len(matches) != 74:
                lines.append("Coverage differs from the 74-match benchmark. Review the source schedule.")
            for item in matches:
                count = db.execute("SELECT count(*) FROM innings WHERE match_id=? AND super_over=0",
                                   (item["id"],)).fetchone()[0]
                if count != 2 or item["result"] != "win" or item["method"]:
                    lines.append(f"- {item['id']}: {item['result']}, {count} regulation innings"
                                 + (f", {item['method']}" if item["method"] else ""))
                if count > 2 or (item["winner"] and count != 2):
                    errors.append(f"{season}: unexpected regulation innings for {item['id']}")
            deliveries, bat, extras, runs, wickets = db.execute(f"""
              SELECT count(*),sum(d.bat_runs),sum(d.extras_runs),sum(d.total),
                sum((SELECT count(*) FROM json_each(d.wickets) w WHERE w.value->>'kind' IN ({credited})))
              FROM deliveries d JOIN innings i ON i.match_id=d.match_id AND i.number=d.innings
              WHERE d.season=? AND i.super_over=0
            """, season_args).fetchone()
            player_runs, player_wickets = db.execute(
                "SELECT sum(runs),sum(wickets) FROM season_stats WHERE season=?", season_args,
            ).fetchone()
            if player_runs != bat or runs != bat + extras or player_wickets != wickets:
                errors.append(f"{season}: player batting/bowling totals do not reconcile")
            innings, super_overs = db.execute(
                "SELECT count(*),sum(super_over) FROM innings WHERE season=?", season_args,
            ).fetchone()
            lines.append(f"- {innings} innings ({super_overs} Super Overs), {deliveries} regulation deliveries, "
                         f"{bat} batter runs, {extras} delivery extras, {wickets} bowler wickets.")
            if db.execute("""
              SELECT count(*) FROM deliveries d WHERE season=? AND
              (NOT EXISTS(SELECT 1 FROM player_aliases p WHERE p.player_id=d.batter AND p.season=d.season)
               OR NOT EXISTS(SELECT 1 FROM player_aliases p WHERE p.player_id=d.bowler AND p.season=d.season))
            """, season_args).fetchone()[0]:
                errors.append(f"{season}: dangling delivery player IDs")
            aliases = db.execute("""SELECT alias,count(DISTINCT player_id) AS slots FROM player_aliases
              WHERE season=? GROUP BY alias HAVING slots>1""", season_args).fetchall()
            for alias, count in aliases:
                lines.append(f"- Alias collision: {alias} maps to {count} distinct registry IDs. No merge applied.")
            lines.append("")
        reference = ROOT / "data/history/standings_reference.csv"
        if reference.is_file():
            fields = ("played", "won", "lost", "no_result", "points", "net_run_rate")
            checked = 0
            with reference.open(newline="") as stream:
                for expected in csv.DictReader(stream):
                    if int(expected["season"]) not in years:
                        continue
                    current = db.execute("SELECT * FROM standings WHERE season=? AND team=?",
                                         (expected["season"], expected["team"])).fetchone()
                    if not current or any(current[field] != float(expected[field]) for field in fields):
                        errors.append(f"{expected['season']}: standings reference mismatch for {expected['team']}")
                    checked += 1
            lines.append(f"Official standings rows cross-checked: {checked}.")
    lines += ["## Result", *(errors or ["All structural and reconciliation checks passed."]), ""]
    return "\n".join(lines), not errors


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=HISTORY)
    parser.add_argument("--output", type=Path, default=Path("var/data-validation.md"))
    args = parser.parse_args()
    report, valid = validate(args.db, seasons())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(report)
    print(report)
    if not valid:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
