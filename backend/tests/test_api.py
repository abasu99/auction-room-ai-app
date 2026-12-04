from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.api.main import create_app
from backend.tests.test_workflow import BRIEF


def test_api_restarts_at_approval(tmp_path: Path) -> None:
    deliveries = []

    class TestEmail:
        def send(self, key: str, recipient: str, subject: str, body: str) -> str:
            deliveries.append((key, recipient, subject, body))
            return "test-receipt"

    sender = TestEmail()
    with TestClient(create_app(tmp_path, require_live=False, email=sender)) as client:
        response = client.post("/runs", json={"brief": BRIEF})
        assert response.status_code == 202
        assert response.headers["X-Request-ID"]
        url = "/runs/" + response.json()["id"]
        assert "shortlist" in client.get(f"{url}/events").text
    with TestClient(create_app(tmp_path, require_live=False, email=sender)) as client:
        for gate in ("shortlist", "bids", "outreach"):
            state = client.get(url).json()
            assert state["status"] == "paused" and state["gate"]["gate"] == gate
            decision: dict[str, object] = {"action": "approve", "gate": state["gate"]["id"]}
            if gate == "outreach":
                assert not deliveries
                assert client.post(f"{url}/resume", json=decision).status_code == 422
                draft = state["state"]["drafts"][0]
                decision["recipients"] = {draft["player_id"]: "wrong"}
                assert client.post(f"{url}/resume", json=decision).status_code == 422
                decision["recipients"] = {draft["player_id"]: "scout@example.com"}
                decision["drafts"] = {draft["player_id"]: "Approved message"}
            assert client.post(f"{url}/resume", json=decision).status_code == 202
            assert client.post(f"{url}/resume", json=decision).status_code == 409
        result = client.get(url).json()
        assert result["status"] == "completed"
        assert result["state"]["outreach"][0]["recipient"] == "scout@example.com"
        assert len(deliveries) == 1 and deliveries[0][3] == "Approved message"
        assert client.get(f"{url}/report/pdf").content.startswith(b"%PDF")


def test_configured_auction_data_uses_supplied_purse(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json
    from shutil import copyfile
    from zipfile import ZipFile

    from backend.app.data.store import ROOT

    inputs = tmp_path / "inputs"
    inputs.mkdir()
    copyfile(ROOT / "data/auction_pool.csv", inputs / "auction_pool.csv")
    data = json.loads((ROOT / "data/franchises.json").read_text())
    data["synthetic"] = False
    data["franchises"][0]["purse_cr"] = 19
    (inputs / "franchises.json").write_text(json.dumps(data))
    match = ROOT / "data/sample/1426312.json"
    with ZipFile(inputs / "ipl_json.zip", "w") as archive:
        archive.write(match, match.name)
    monkeypatch.setenv("AUCTION_DATA_DIR", str(inputs))
    with TestClient(create_app(tmp_path / "var", require_live=False)) as client:
        config = client.get("/config").json()
        assert config["email"] == "disabled"
        assert config["pool_season"] == 2026
        assert client.get("/franchises/CSK").json()["purse_cr"] == 19
        assert client.get("/runs").json() == []
        assert (tmp_path / "var/live/stats.sqlite").is_file()


def test_runtime_requires_verified_inputs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AUCTION_DATA_DIR", raising=False)
    with TestClient(create_app(tmp_path, auth_enabled=False)) as client:
        assert client.get("/health").json()["status"] == "setup_required"
        assert any("Set AUCTION_DATA_DIR" in issue for issue in client.get("/config").json()["setup_issues"])
        assert client.post("/runs", json={"brief": BRIEF}).status_code == 503


def test_startup_reports_missing_pool_and_email_together(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    for name in ("franchises.json", "ipl_json.zip"):
        (inputs / name).touch()
    monkeypatch.setenv("AUCTION_DATA_DIR", str(inputs))
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "fixture-key")
    for name in ("SMTP_HOST", "SMTP_USERNAME", "SMTP_PASSWORD", "SMTP_FROM"):
        monkeypatch.delenv(name, raising=False)
    with TestClient(create_app(tmp_path / "var", auth_enabled=False)) as client:
        result = client.get("/config").json()
        assert not result["ready"]
        message = " ".join(result["setup_issues"])
    assert "Missing required auction inputs: auction_pool.csv" in message
    assert "Set email settings: SMTP_HOST, SMTP_USERNAME, SMTP_PASSWORD, SMTP_FROM" in message
    assert "fixture-key" not in message
