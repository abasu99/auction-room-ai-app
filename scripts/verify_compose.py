"""Smoke-test the running Compose stack, including a real API process restart."""

import json
import subprocess
import time
from typing import Any
from urllib.error import URLError
from urllib.request import Request, urlopen

API = "http://localhost:8000"


def call(route: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    request = Request(API + route, json.dumps(payload).encode() if payload is not None else None,
                      {"Content-Type": "application/json"})
    with urlopen(request, timeout=5) as response:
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
    run = call("/runs", {"brief": "Find an Indian seamer for the death under Rs 4 Cr.", "team": "CSK"})
    route = f"/runs/{run['id']}"
    approve(route, "shortlist")
    before = wait(route, "bids")
    state = before["state"]
    top = state["bid_plan"][0]
    call("/simulate/auction", {"run_id": run["id"], "sale": {
        "player_id": top["player_id"], "team": "CSK", "price_cr": top["base_price_cr"],
    }})
    updated = wait(route, "bids")
    assert updated["gate"]["id"] != before["gate"]["id"]
    assert updated["state"]["bid_plan"][0]["player_id"] != top["player_id"]
    assert updated["state"]["franchise"]["purse_cr"] < state["franchise"]["purse_cr"]
    subprocess.run(["docker", "compose", "restart", "api"], check=True)
    wait("/health")
    assert wait(route, "bids")["gate"]["id"] == updated["gate"]["id"]
    approve(route, "bids")
    approve(route, "outreach")
    completed = wait(route)
    assert completed["state"]["dossiers"]["board"]
    with urlopen(f"{API}{route}/report/pdf", timeout=5) as pdf:
        assert pdf.read(4) == b"%PDF"
    print("Compose replay, Postgres restart, approval and PDF export passed")


if __name__ == "__main__":
    main()
