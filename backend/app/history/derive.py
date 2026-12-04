"""Reproducible IPL aggregates. Super Overs are retained in raw data only."""

from collections import defaultdict
from pathlib import Path
from typing import Any

from backend.app.data.store import connect
from backend.app.history.store import CREDITED, PROVENANCE

ALL_OUT = CREDITED | {"run out", "retired out", "obstructing the field", "hit the ball twice", "timed out"}
MIN_BALLS = 24
RULES = "https://www.iplt20.com/playing-conditions"


def balls_from_overs(overs: float) -> int:
    whole = int(overs)
    return whole * 6 + round((overs - whole) * 10)


def adjusted_nrr(match: Any, first: Any, second: Any) -> tuple[int, int, int, int] | None:
    quota = balls_from_overs(second["target_overs"] or match["scheduled_overs"])
    first_balls = match["scheduled_overs"] * 6 if first["outs"] >= 10 else first["balls"]
    second_balls = quota if second["outs"] >= 10 else second["balls"]
    first_runs = first["runs"]
    if match["method"]:
        if match["method"] not in {"D/L", "DLS"} or not second["target_runs"]:
            return None
        if second["balls"] < quota and match["winner"] == first["team"] and second["outs"] < 10:
            # In an interrupted chase Cricsheet supplies the recorded target; the
            # par score is target minus one and uses the actual balls faced.
            quota = second["balls"]
        first_runs, first_balls = second["target_runs"] - 1, quota
    return (first_runs, first_balls, second["runs"], second_balls) if first_balls and second_balls else None


def derive(path: Path) -> None:
    credited = ",".join(f"'{name}'" for name in sorted(CREDITED))
    all_out = ",".join(f"'{name}'" for name in sorted(ALL_OUT))
    with connect(path) as db:
        db.executescript(f"""
        CREATE TEMP TABLE balls AS
        SELECT d.*, i.team, m.venue, CASE WHEN i.team=m.home THEN m.away ELSE m.home END opposition,
               CASE WHEN over_no<6 THEN 'powerplay' WHEN over_no<15 THEN 'middle' ELSE 'death' END phase,
               p.bowling_type, b.batting_hand,
               (SELECT count(*) FROM json_each(d.wickets) w WHERE w.value->>'kind' IN ({credited})) wickets_bowler
        FROM deliveries d JOIN innings i ON i.match_id=d.match_id AND i.number=d.innings
        JOIN matches m ON m.id=d.match_id
        LEFT JOIN players p ON p.id=d.bowler AND p.season=d.season
        LEFT JOIN players b ON b.id=d.batter AND b.season=d.season
        WHERE i.super_over=0;
        CREATE TEMP TABLE dismissals AS
        SELECT match_id, innings, season, phase, bowling_type, source, source_url, retrieved_at,
          w.value->>'player_id' AS player_id, w.value->>'kind' AS kind,
          w.value->'fielders' AS fielders FROM balls, json_each(wickets) w;
        CREATE TEMP TABLE appearances AS SELECT season, player_id, count(DISTINCT match_id) matches
        FROM squads GROUP BY season,player_id;
        CREATE TEMP TABLE batting_innings AS SELECT season,batter,match_id,innings,
          sum(bat_runs) runs,sum(faced) balls,sum(boundary) boundaries,sum(faced AND bat_runs=0) dots
        FROM balls GROUP BY season,batter,match_id,innings;
        CREATE TEMP TABLE bowling_innings AS SELECT season,bowler,match_id,innings,
          sum(legal) balls,sum(conceded) runs,sum(wickets_bowler) wickets,sum(legal AND total=0) dots
        FROM balls GROUP BY season,bowler,match_id,innings;
        CREATE TEMP TABLE fielding AS SELECT season, f.value AS player_id,
          sum(kind IN ('caught','caught and bowled')) catches,sum(kind='stumped') stumpings,sum(kind='run out') run_outs
        FROM dismissals, json_each(fielders) f WHERE f.value IS NOT NULL GROUP BY season, f.value;
        CREATE TEMP TABLE fielding_bowler AS SELECT b.season,b.bowler player_id,count(*) catches
        FROM balls b, json_each(wickets) w
        WHERE w.value->>'kind'='caught and bowled' AND json_array_length(w.value->'fielders')=0
        GROUP BY b.season,b.bowler;
        BEGIN;
        DROP TABLE IF EXISTS season_stats;
        CREATE TABLE season_stats AS
        WITH batting AS (
          SELECT season,batter,count(*) innings,sum(runs) runs,sum(balls) balls,sum(boundaries) boundaries,
            sum(dots) dots,max(runs) highest,sum(runs BETWEEN 50 AND 99) fifties,sum(runs>=100) hundreds
          FROM batting_innings GROUP BY season,batter
        ), outs AS (
          SELECT season,player_id,count(*) outs FROM dismissals WHERE kind IN ({all_out}) GROUP BY season,player_id
        ), bowling AS (
          SELECT season,bowler,count(DISTINCT match_id) matches,sum(balls) balls,sum(runs) runs,
                 sum(wickets) wickets,sum(dots) dots FROM bowling_innings GROUP BY season,bowler
        ), best AS (
          SELECT *,row_number() OVER (PARTITION BY season,bowler ORDER BY wickets DESC,runs,match_id) rn
          FROM bowling_innings
        )
        SELECT p.id player_id,p.name,coalesce(a.matches,0) matches,coalesce(b.innings,0) batting_innings,
            coalesce(b.runs,0) runs,coalesce(b.balls,0) batting_balls,coalesce(o.outs,0) dismissals,
            round(1.0*b.runs/nullif(o.outs,0),3) batting_average,
            round(100.0*b.runs/nullif(b.balls,0),3) batting_strike_rate,b.fifties,b.hundreds,b.highest,
            b.boundaries,round(100.0*b.dots/nullif(b.balls,0),3) batting_dot_pct,
            coalesce(w.matches,0) bowling_matches,coalesce(w.balls,0) bowling_balls,
            CASE WHEN w.balls IS NOT NULL THEN printf('%d.%d',w.balls/6,w.balls%6) END bowling_overs,
            coalesce(w.runs,0) runs_conceded,coalesce(w.wickets,0) wickets,
            round(6.0*w.runs/nullif(w.balls,0),3) economy,round(1.0*w.runs/nullif(w.wickets,0),3) bowling_average,
            round(1.0*w.balls/nullif(w.wickets,0),3) bowling_strike_rate,
            round(100.0*w.dots/nullif(w.balls,0),3) bowling_dot_pct,
            CASE WHEN x.bowler IS NOT NULL THEN printf('%d/%d',x.wickets,x.runs) END best_figures,
            coalesce(f.catches,0)+coalesce(g.catches,0) catches,coalesce(f.stumpings,0) stumpings,
            coalesce(f.run_outs,0) run_outs,p.source,p.source_url,p.retrieved_at,p.season,p.synthetic,
            1 derived_from_stats
        FROM players p LEFT JOIN appearances a ON a.season=p.season AND a.player_id=p.id
        LEFT JOIN batting b ON b.season=p.season AND b.batter=p.id
        LEFT JOIN outs o ON o.season=p.season AND o.player_id=p.id
        LEFT JOIN bowling w ON w.season=p.season AND w.bowler=p.id
        LEFT JOIN best x ON x.season=p.season AND x.bowler=p.id AND x.rn=1
        LEFT JOIN fielding f ON f.season=p.season AND f.player_id=p.id
        LEFT JOIN fielding_bowler g ON g.season=p.season AND g.player_id=p.id;
        CREATE UNIQUE INDEX season_player ON season_stats(player_id,season);
        DROP TABLE IF EXISTS phase_stats;
        CREATE TABLE phase_stats AS
        WITH expanded AS (
         SELECT *, 'batting' discipline,batter player_id,'all' split,faced sample,bat_runs runs,0 dismissals,
           faced AND bat_runs=0 dot FROM balls
         UNION ALL SELECT *, 'batting',batter,bowling_type,faced,bat_runs,0,faced AND bat_runs=0
           FROM balls WHERE bowling_type IN ('pace','spin')
         UNION ALL SELECT *, 'bowling',bowler,'all',legal,conceded,wickets_bowler,legal AND total=0 FROM balls
         UNION ALL SELECT *, 'bowling',bowler,batting_hand,legal,conceded,wickets_bowler,legal AND total=0
           FROM balls WHERE batting_hand IN ('left','right')
        ), outs AS (
          SELECT season,phase,player_id,'all' split,count(*) outs FROM dismissals
          WHERE kind IN ({all_out}) GROUP BY season,phase,player_id
          UNION ALL SELECT season,phase,player_id,bowling_type,count(*) FROM dismissals
          WHERE kind IN ({all_out}) AND bowling_type IN ('pace','spin') GROUP BY season,phase,player_id,bowling_type
        )
        SELECT b.season,b.player_id,b.discipline,b.phase,b.split,sum(b.sample) balls,sum(b.runs) runs,
          sum(b.dismissals) wickets,coalesce(o.outs,0) dismissals,
          round(sum(b.runs)* CASE b.discipline WHEN 'bowling' THEN 6.0 ELSE 100.0 END/nullif(sum(b.sample),0),3) rate,
          round(100.0*sum(b.dot)/nullif(sum(b.sample),0),3) dot_pct,
          round(100.0*sum(b.boundary)/nullif(sum(b.sample),0),3) boundary_pct,
          sum(b.sample)>={MIN_BALLS} meets_minimum,round(min(1.0,sum(b.sample)/72.0),3) confidence,
          b.source,b.source_url,max(b.retrieved_at) retrieved_at,b.synthetic,1 derived_from_stats
        FROM expanded b LEFT JOIN outs o ON b.discipline='batting' AND b.season=o.season
             AND b.phase=o.phase AND b.player_id=o.player_id AND b.split=o.split
        GROUP BY b.season,b.player_id,b.discipline,b.phase,b.split;
        CREATE UNIQUE INDEX phase_player ON phase_stats(player_id,season,discipline,phase,split);
        DROP TABLE IF EXISTS matchups;
        CREATE TABLE matchups AS
        SELECT season,batter player_id,bowler opponent,sum(faced) balls,sum(bat_runs) runs,
          sum(wickets_bowler) bowler_wickets,sum(boundary) boundaries,source,source_url,
          max(retrieved_at) retrieved_at,synthetic,1 derived_from_stats
        FROM balls GROUP BY season,batter,bowler HAVING sum(faced)>={MIN_BALLS};
        CREATE INDEX matchup_player ON matchups(player_id,season);
        DROP TABLE IF EXISTS head_to_head;
        CREATE TABLE head_to_head AS
        SELECT season,min(home,away) team_a,max(home,away) team_b,count(*) matches,
          sum(coalesce(winner=min(home,away),0)) team_a_wins,sum(coalesce(winner=max(home,away),0)) team_b_wins,
          sum(winner IS NULL) unresolved,source,source_url,max(retrieved_at) retrieved_at,synthetic,1 derived_from_stats
        FROM matches GROUP BY season,min(home,away),max(home,away);
        CREATE TEMP TABLE scores AS
        SELECT i.match_id,i.number,i.season,i.team,i.target_runs,i.target_overs,
          sum(d.total)+i.penalty_before+i.penalty_after runs,sum(d.legal) balls,
          sum((SELECT count(*) FROM json_each(d.wickets) w WHERE w.value->>'kind' IN ({all_out}))) outs
        FROM innings i JOIN deliveries d ON d.match_id=i.match_id AND d.innings=i.number
        WHERE i.super_over=0 GROUP BY i.match_id,i.number;
        DROP TABLE IF EXISTS venue_stats;
        CREATE TABLE venue_stats AS
        WITH v AS (
          SELECT season,venue,count(DISTINCT match_id) delivery_matches,
            sum(boundary) boundaries,sum(faced) balls,
            round(6.0*sum(CASE WHEN bowling_type='pace' THEN conceded END)
              /nullif(sum(CASE WHEN bowling_type='pace' THEN legal END),0),3) pace_economy,
            round(6.0*sum(CASE WHEN bowling_type='spin' THEN conceded END)
              /nullif(sum(CASE WHEN bowling_type='spin' THEN legal END),0),3) spin_economy,
            source,source_url,max(retrieved_at) retrieved_at,synthetic
          FROM balls GROUP BY season,venue
        ), innings_scores AS (
          SELECT m.season,m.venue,round(avg(CASE WHEN s.number=1 THEN s.runs END),3) first_innings_avg,
            round(avg(CASE WHEN s.number=2 THEN s.runs END),3) second_innings_avg,
            round(100.0*sum(s.number=2 AND coalesce(m.winner=s.team,0))
              /nullif(sum(s.number=2 AND m.winner IS NOT NULL),0),3) chasing_win_pct
          FROM scores s JOIN matches m ON m.id=s.match_id GROUP BY m.season,m.venue
        )
        SELECT v.*,round(100.0*v.boundaries/nullif(v.balls,0),3) boundary_pct,i.first_innings_avg,
          i.second_innings_avg,i.chasing_win_pct,1 derived_from_stats
        FROM v LEFT JOIN innings_scores i ON v.season=i.season AND v.venue=i.venue;
        DROP TABLE IF EXISTS standings;
        CREATE TABLE standings (
          team TEXT, played INTEGER, won INTEGER, lost INTEGER, no_result INTEGER, tied INTEGER,
          points INTEGER, net_run_rate REAL, nrr_exclusions INTEGER, {PROVENANCE}, derived_from_stats INTEGER,
          PRIMARY KEY(season,team)
        );
        """)
        standings(db)
        derive_awards(db)


def standings(db: Any) -> None:
    records: dict[tuple[int, str], list[int]] = defaultdict(lambda: [0] * 11)
    stamps: dict[int, str] = {}
    for match in db.execute("SELECT * FROM matches WHERE lower(stage)='league'"):
        season = match["season"]
        stamps[season] = max(stamps.get(season, ""), match["retrieved_at"])
        match_scores = list(db.execute("SELECT * FROM scores WHERE match_id=? ORDER BY number", (match["id"],)))
        winner = match["winner"]
        score = adjusted_nrr(match, *match_scores) if len(match_scores) == 2 and winner else None
        for team in (match["home"], match["away"]):
            row = records[(season, team)]
            row[0] += 1
            row[1] += winner == team
            row[2] += winner is not None and winner != team
            row[3] += winner is None and match["result"] != "tie"
            row[4] += winner is None and match["result"] == "tie"
            row[5] += 2 if winner == team else 1 if winner is None else 0
            if score:
                runs, balls, against, bowled = score if match_scores[0]["team"] == team else (*score[2:], *score[:2])
                row[6] += runs
                row[7] += balls
                row[8] += against
                row[9] += bowled
            elif winner:
                row[10] += 1
    for (season, team), row in records.items():
        nrr = round(6 * (row[6] / row[7] - row[8] / row[9]), 3) if row[7] and row[9] and not row[10] else None
        db.execute("INSERT INTO standings VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (team, *row[:6], nrr, row[10], "Cricsheet and IPL result supplements", RULES,
                    stamps[season], season, 0, 1))


def derive_awards(db: Any) -> None:
    db.execute("DELETE FROM awards WHERE source='Cricsheet'")
    for match in db.execute("SELECT * FROM matches WHERE lower(stage)='final' AND winner IS NOT NULL"):
        for award, team in (("champion", match["winner"]),
                            ("runner_up", match["away"] if match["winner"] == match["home"] else match["home"])):
            db.execute("INSERT OR IGNORE INTO awards VALUES (?,?,?, ?,?,?,?,?)",
                       (award, None, team, match["source"], match["source_url"], match["retrieved_at"], match["season"], 0))
    for label, metric in (("runs_leader", "runs"), ("wickets_leader", "wickets")):
        rows = db.execute(f"""
          SELECT s.* FROM season_stats s
          WHERE {metric}>0 AND {metric}=(SELECT max({metric}) FROM season_stats WHERE season=s.season)
          ORDER BY season,player_id
        """).fetchall()
        counts: dict[int, int] = defaultdict(int)
        for row in rows:
            counts[row["season"]] += 1
        for row in rows:
            award = label if counts[row["season"]] == 1 else f"{label}_tie_{row['player_id']}"
            db.execute("INSERT OR IGNORE INTO awards VALUES (?,?,NULL,?,?,?,?,?)",
                       (award, row["player_id"], row["source"], row["source_url"], row["retrieved_at"], row["season"], 0))
