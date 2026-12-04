from pathlib import Path

from backend.app.data.store import ROOT, connect
from backend.app.history.store import ingest_history


def test_import_is_idempotent(tmp_path: Path) -> None:
    path = tmp_path / "history.sqlite"
    match = ROOT / "data/sample/1426312.json"
    assert ingest_history(path, match, (2024,)) == {2024: 1}
    assert ingest_history(path, match, (2024,)) == {2024: 1}
    with connect(path) as db:
        assert db.execute("SELECT count(*) FROM matches").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM innings").fetchone()[0] == 2
        assert db.execute("SELECT count(*) FROM deliveries WHERE non_striker IS NULL").fetchone()[0] == 0


def test_hand_checked_season_and_phase_metrics(tmp_path: Path) -> None:
    import json

    from backend.app.history.derive import derive

    def ball(runs: int, extras: dict[str, int] | None = None, kind: str = "") -> dict:
        extras = extras or {}
        return {"batter": "A", "non_striker": "C", "bowler": "B", "extras": extras,
                "runs": {"batter": runs, "extras": sum(extras.values()), "total": runs + sum(extras.values())},
                "wickets": [{"kind": kind, "player_out": "A", "fielders": [{"name": "D"}]}] if kind else []}

    fixture = tmp_path / "game.json"
    fixture.write_text(json.dumps({"info": {
        "season": 2024, "dates": ["2024-04-01"], "teams": ["Chennai Super Kings", "Mumbai Indians"],
        "toss": {"winner": "Mumbai Indians", "decision": "field"},
        "registry": {"people": {"A": "a", "B": "b", "C": "c", "D": "d"}},
        "players": {"Chennai Super Kings": ["A", "C"], "Mumbai Indians": ["B", "D"]},
        "outcome": {"winner": "Chennai Super Kings", "by": {"runs": 4}},
        "venue": "Test Ground",
    }, "innings": [
        {"team": "Chennai Super Kings", "overs": [{"over": 15, "deliveries": [
            ball(4), ball(0, {"wides": 1}), ball(0, {"legbyes": 1}), ball(0, kind="caught"),
        ]}]},
        {"team": "Mumbai Indians", "overs": [{"over": 0, "deliveries": [
            {"batter": "D", "non_striker": "B", "bowler": "C",
             "runs": {"batter": 2, "extras": 0, "total": 2}},
        ]}]},
    ]}))
    path = tmp_path / "history.sqlite"
    ingest_history(path, fixture, (2024,))
    derive(path)
    with connect(path) as db:
        assert tuple(db.execute("SELECT runs,batting_balls,dismissals,batting_average FROM season_stats "
                                "WHERE player_id='a'").fetchone()) == (4, 3, 1, 4.0)
        assert tuple(db.execute("SELECT balls,runs,wickets,rate FROM phase_stats WHERE "
                                "player_id='b' AND discipline='bowling' AND phase='death'").fetchone()) == (3, 5, 1, 10)
        assert db.execute("SELECT catches FROM season_stats WHERE player_id='d'").fetchone()[0] == 1
        assert tuple(db.execute("SELECT first_innings_avg,second_innings_avg,chasing_win_pct FROM "
                                "venue_stats").fetchone()) == (6, 2, 0)
        assert tuple(db.execute("SELECT points,net_run_rate FROM standings WHERE team='CSK'").fetchone()) == (2, 0)
        assert db.execute("SELECT count(*) FROM matchups").fetchone()[0] == 0
        assert db.execute("SELECT team_a_wins FROM head_to_head").fetchone()[0] == 1


def test_history_api_and_citation_filters(tmp_path: Path, monkeypatch) -> None:
    from fastapi.testclient import TestClient

    from backend.app.api.main import create_app
    from backend.app.history.derive import derive

    monkeypatch.setenv("HANDBOOK_SEASONS", "2024")
    monkeypatch.delenv("AUCTION_DATA_DIR", raising=False)
    history = tmp_path / "handbook.sqlite"
    ingest_history(history, ROOT / "data/sample/1426312.json")
    derive(history)
    with TestClient(create_app(tmp_path, require_live=False)) as client:
        assert client.get("/seasons").json()["seasons"] == [{"season": 2024, "matches": 1}]
        assert client.get("/seasons/2022").status_code == 404
        assert client.get("/matches/1426312/deliveries").json()[0]["ball"] == 1
        result = client.get("/handbook/search", params={
            "q": "standings", "season": 2024, "doc_type": "season", "recent": "true",
        })
        assert result.status_code == 200
        assert result.json()
        assert {r["document_id"] for r in result.json()} == {"season-2024"}
        assert all(r["page"] >= 6 and r["source_url"].startswith("https://") for r in result.json())


def test_offline_champion_answer_uses_the_season_winner() -> None:
    from backend.app.core.llm import LLM
    from backend.app.rag.chat import answer_question, knowledge_index

    response = answer_question("Who won IPL in 2022?", knowledge_index(), LLM())
    assert response.supported and "Gujarat Titans won the title" in response.answer
    assert response.sources[0].title == "IPL 2022 season and standings"
