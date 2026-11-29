import json
import os
from pathlib import Path
from typing import Any, Protocol

import httpx

from backend.app.core.llm import retry
from backend.app.core.models import Franchise, Player, PlayerProfile
from backend.app.data.store import ROOT, connect


class StatsTool:
    def __init__(self, path: Path) -> None:
        self.path = path

    def pool(self, profile: PlayerProfile) -> list[Player]:
        with connect(self.path) as db:
            rows = db.execute("""
                SELECT * FROM pool WHERE (? IS NULL OR role=?)
                AND (? IS NULL OR base_price_cr<=?)
                AND (? IS NULL OR is_overseas=?)
                AND (? IS NULL OR bowling_style=?)
                AND (? IS NULL OR batting_hand=?)
                ORDER BY base_price_cr, player_id
                """, tuple(value for value in (
                    profile.role, profile.budget_cap_cr, profile.overseas,
                    profile.bowling_style, profile.batting_hand,
                ) for _ in range(2))).fetchall()
        return [Player.model_validate(dict(row) | {"age": row["age"] or None}) for row in rows]

    def player(self, pid: str) -> Player | None:
        with connect(self.path) as db:
            row = db.execute("SELECT * FROM pool WHERE player_id=?", (pid,)).fetchone()
        return Player.model_validate(dict(row) | {"age": row["age"] or None}) if row else None

    def stats(self, pid: str) -> list[dict[str, Any]]:
        with connect(self.path) as db:
            rows = db.execute(
                "SELECT * FROM stats WHERE player_id=? ORDER BY discipline,phase,matchup", (pid,)
            ).fetchall()
        return [
            {"id": f"stat:{pid}:{row['discipline']}:{row['phase']}:{row['matchup']}",
             "phase": row["phase"], "discipline": row["discipline"], "matchup": row["matchup"],
             **json.loads(row["metrics"])}
            for row in rows
        ]


class PurseTool:
    def __init__(self, file: Path = ROOT / "data/franchises.json") -> None:
        scenario = json.loads(file.read_text())
        self.franchises = {item["id"]: Franchise.model_validate(item)
                           for item in scenario["franchises"]}
        self.max_squad = int(os.getenv("MAX_SQUAD", scenario["assumptions"]["max_squad"]))
        self.max_overseas = int(os.getenv("MAX_OVERSEAS", scenario["assumptions"]["max_overseas"]))

    def get(self, team: str) -> Franchise:
        return self.franchises[team].model_copy(deep=True)


class SearchTool(Protocol):
    def search(self, query: str) -> list[dict[str, str]]: ...


class MockSearch:
    def search(self, query: str) -> list[dict[str, str]]:
        return []


class BraveSearch:
    def search(self, query: str) -> list[dict[str, str]]:
        def send() -> httpx.Response:
            result = httpx.get("https://api.search.brave.com/res/v1/web/search",
                               headers={"X-Subscription-Token": os.environ["BRAVE_API_KEY"]},
                               params={"q": query, "count": 3}, timeout=6)
            result.raise_for_status()
            return result

        return [{key: str(item.get(key, "")) for key in ("title", "url", "description")}
                for item in retry(send).json().get("web", {}).get("results", [])]
