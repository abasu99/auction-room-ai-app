"""Smoke-test the running Compose stack, including a real API process restart."""

import getpass
import json
import os
import subprocess
import time
from http.cookiejar import CookieJar
from typing import Any
from urllib.error import URLError
from urllib.request import HTTPCookieProcessor, Request, build_opener

API = f"http://localhost:{os.getenv('API_PORT', '8000')}"
CLIENT = build_opener(HTTPCookieProcessor(CookieJar()))


def call(route: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    request = Request(API + route, json.dumps(payload).encode() if payload is not None else None,
                      {"Content-Type": "application/json"})
    with CLIENT.open(request, timeout=5) as response:
        return json.load(response)


def wait(route: str, gate: str | None = None) -> dict[str, Any]:
    for _ in range(60):
        try:
            view = call(route)
        except (URLError, ConnectionError, TimeoutError):
            time.sleep(0.5)
            continue
        if gate is None and view.get("status") in {"ok", "completed"}:
            return view
        if gate and view.get("status") == "paused" and view["gate"]["gate"] == gate:
            return view
        if view.get("status") == "failed":
            raise RuntimeError(view)
        time.sleep(0.5)
    raise TimeoutError(f"{route} did not reach {gate or 'ready'}")


def approve(route: str, gate: str) -> None:
    view = wait(route, gate)
    call(f"{route}/resume", {"gate": view["gate"]["id"], "action": "approve"})


def main() -> None:
    wait("/health")
    username = os.getenv("AUCTIONFORGE_TEST_USER") or input("Approver username: ")
    password = getpass.getpass("Approver password: ")
    session = call("/auth/login", {"username": username, "password": password})
    assert session["user"]["role"] == "approver"
    run = call("/runs", {"brief": "Find an Indian seamer for the death under Rs 4 Cr.", "team": "CSK"})
    route = f"/runs/{run['id']}"
    approve(route, "shortlist")
    before = wait(route, "bids")
    subprocess.run(["docker", "compose", "restart", "api"], check=True)
    wait("/health")
    assert wait(route, "bids")["gate"]["id"] == before["gate"]["id"]
    approve(route, "bids")
    outreach = wait(route, "outreach")
    call(f"{route}/resume", {"gate": outreach["gate"]["id"], "action": "reject"})
    completed = wait(route)
    assert completed["state"]["dossiers"]["board"]
    with CLIENT.open(f"{API}{route}/report/pdf", timeout=5) as pdf:
        assert pdf.read(4) == b"%PDF"
    print("Compose Postgres restart, approval and PDF export passed")


if __name__ == "__main__":
    main()
