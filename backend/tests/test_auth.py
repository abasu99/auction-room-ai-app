from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.api.main import create_app
from backend.app.core.auth import Accounts, account_path
from backend.tests.test_workflow import BRIEF

PASSWORD = "only-for-rbac-tests"


def test_roles_and_approval_audit(tmp_path: Path) -> None:
    accounts = Accounts(account_path(tmp_path))
    accounts.setup()
    accounts.upsert("reviewer", "viewer", PASSWORD)
    accounts.upsert("scout", "analyst", PASSWORD)
    accounts.upsert("lead", "approver", PASSWORD)

    with TestClient(create_app(tmp_path, require_live=False, auth_enabled=True)) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/runs").status_code == 401
        assert client.get("/runs/unknown/events").status_code == 401
        assert client.get("/knowledge/ipl-handbook.pdf").status_code == 401
        assert client.post("/auth/login", json={"username": "reviewer", "password": "wrong"}).status_code == 401
        reviewer = client.post("/auth/login", json={"username": "reviewer", "password": PASSWORD})
        assert reviewer.status_code == 200
        assert "httponly" in reviewer.headers["set-cookie"].lower()
        assert "samesite=strict" in reviewer.headers["set-cookie"].lower()
        assert client.get("/runs").status_code == 200
        assert client.post("/runs", json={"brief": BRIEF}).status_code == 403
        assert client.post("/chat", json={"question": "IPL auction"}).status_code == 403

        assert client.post("/auth/login", json={"username": "scout", "password": PASSWORD}).status_code == 200
        created = client.post("/runs", json={"brief": BRIEF})
        assert created.status_code == 202
        route = "/runs/" + created.json()["id"]
        run = client.get(route).json()
        assert run["state"]["created_by"] == "scout"
        action = {"gate": run["gate"]["id"], "action": "approve", "actor": "spoofed"}
        assert client.post(route + "/resume", json=action).status_code == 403

        assert client.post("/auth/login", json={"username": "lead", "password": PASSWORD}).status_code == 200
        assert client.post(route + "/resume", json=action,
                           headers={"Origin": "https://example.org"}).status_code == 403
        assert client.post(route + "/resume", json=action,
                           headers={"Origin": "http://testserver"}).status_code == 202
        next_state = client.get(route).json()
        assert next_state["gate"]["gate"] == "bids"
        assert next_state["state"]["approvals"][-1]["actor"] == "lead"
        assert client.post("/auth/logout").status_code == 204
        assert client.get("/auth/session").json() == {"user": None}


def test_password_or_role_change_revokes_existing_session(tmp_path: Path) -> None:
    accounts = Accounts(account_path(tmp_path))
    accounts.setup()
    accounts.upsert("lead", "approver", PASSWORD)
    login = accounts.login("lead", PASSWORD)
    assert login is not None
    user, token = login
    assert user.allows("approver") and accounts.identify(token) == user
    accounts.upsert("lead", "viewer", "changed-test-password")
    assert accounts.identify(token) is None
    assert accounts.login("lead", PASSWORD) is None
