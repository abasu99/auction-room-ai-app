from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.api.main import create_app
from backend.tests.test_workflow import BRIEF


def test_api_restarts_at_approval(tmp_path: Path) -> None:
    with TestClient(create_app(tmp_path)) as client:
        response = client.post("/runs", json={"brief": BRIEF})
        assert response.status_code == 202
        assert response.headers["X-Request-ID"]
        url = "/runs/" + response.json()["id"]
        assert "shortlist" in client.get(f"{url}/events").text
    with TestClient(create_app(tmp_path)) as client:
        for gate in ("shortlist", "bids", "outreach"):
            state = client.get(url).json()
            assert state["status"] == "paused" and state["gate"]["gate"] == gate
            decision = {"action": "approve", "gate": state["gate"]["id"]}
            assert client.post(f"{url}/resume", json=decision).status_code == 202
            assert client.post(f"{url}/resume", json=decision).status_code == 409
        assert client.get(url).json()["status"] == "completed"
        assert client.get(f"{url}/report/pdf").content.startswith(b"%PDF")


def test_replay_at_bid_gate_updates_purse_rank_and_approval(tmp_path: Path) -> None:
    with TestClient(create_app(tmp_path)) as client:
        url = "/runs/" + client.post("/runs", json={"brief": BRIEF}).json()["id"]
        run = client.get(url).json()
        client.post(f"{url}/resume", json={"gate": run["gate"]["id"], "action": "approve"})
        before = client.get(url).json()
        target = before["state"]["bid_plan"][0]
        response = client.post("/simulate/auction", json={
            "run_id": before["id"], "sale": {"player_id": target["player_id"], "team": "CSK",
                                             "price_cr": target["base_price_cr"]},
        })
        assert response.status_code == 202
        after = client.get(url).json()
        assert after["gate"]["gate"] == "bids" and after["gate"]["id"] != before["gate"]["id"]
        state = after["state"]
        assert state["franchise"]["purse_cr"] == 5 - target["base_price_cr"]
        assert len(state["franchise"]["squad"]) == 19
        assert state["replay_diff"][0]["old_rank"] == 1
        assert state["replay_diff"][0]["new_rank"] is None
        assert state["bid_plan"][0]["player_id"] != target["player_id"]
