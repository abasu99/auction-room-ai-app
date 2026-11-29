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
