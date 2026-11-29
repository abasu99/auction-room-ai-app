import json
from pathlib import Path

from backend.app.data.store import connect, ingest


def test_phase_stats_with_extras_and_wickets(tmp_path: Path) -> None:
    path = tmp_path / "stats.sqlite"
    pool = tmp_path / "pool.csv"
    pool.write_text("player_id,name,country,is_overseas,role,batting_hand,bowling_style,"
                    "base_price_cr,age\nb,B,India,0,bowler,right,pace,1,25\n")

    def ball(runs: int, extras: dict[str, int], kind: str = "") -> dict:
        return {"batter": "A", "bowler": "B", "extras": extras,
                "runs": {"batter": runs, "total": runs + sum(extras.values())},
                "wickets": [{"player_out": "A", "kind": kind}] if kind else []}

    source = tmp_path / "match.json"
    source.write_text(json.dumps({
        "info": {"dates": ["2024-01-01"], "registry": {"people": {"A": "a", "B": "b"}}},
        "innings": [{"team": "Test", "overs": [
            {"over": 0, "deliveries": [ball(1, {})]},
            {"over": 15, "deliveries": [
                ball(4, {}), ball(0, {"wides": 1}), ball(0, {"legbyes": 1}),
                ball(0, {}, "run out"), ball(0, {}, "bowled"),
            ]},
        ]}],
    }))
    ingest(path, source, pool)
    with connect(path) as db:
        bowler = json.loads(db.execute("SELECT metrics FROM stats WHERE player_id='b' "
                                       "AND phase='death'").fetchone()[0])
        batter = json.loads(db.execute("SELECT metrics FROM stats WHERE player_id='a' "
                                      "AND phase='death' AND matchup='pace'").fetchone()[0])
    assert (bowler["balls"], bowler["runs"], bowler["wickets"]) == (4, 5, 1)
    assert (bowler["death_economy"], bowler["overs"], bowler["dot_pct"]) == (7.5, "0.4", 50)
    assert (batter["strike_rate"], batter["dismissal_pct"], batter["boundary_pct"]) == (100, 50, 25)
    assert not bowler["meets_minimum"]
