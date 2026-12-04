"""Read-only access to historical IPL records and their citation IDs."""

from pathlib import Path
from typing import Any

from backend.app.data.store import connect
from backend.app.history.documents import citation, venue_id
from backend.app.history.store import seasons


class History:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.years = seasons()

    def rows(self, sql: str, *params: Any) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []
        with connect(self.path) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='season_stats'").fetchone():
                return []
            return [row for raw in db.execute(sql, params)
                    if (row := dict(raw))["season"] in self.years]

    def get_player_history(self, player_id: str) -> dict[str, Any]:
        stats = self.rows("SELECT * FROM season_stats WHERE player_id=? ORDER BY season", player_id)
        phases = self.rows("SELECT * FROM phase_stats WHERE player_id=? ORDER BY season,phase,discipline,split", player_id)
        sales = self.rows("SELECT * FROM auctions WHERE player_id=? ORDER BY season", player_id)
        for row in stats:
            row["id"] = citation(row, "player", player_id)
        for row in phases:
            row["id"] = citation(row, "phase", f"{player_id}:{row['discipline']}:{row['phase']}:{row['split']}")
        for row in sales:
            row["id"] = citation(row, "auction", player_id)
        return {"player_id": player_id, "seasons": stats, "phases": phases, "auctions": sales}

    def get_season_summary(self, year: int) -> dict[str, Any]:
        return {"season": year, "matches": self.rows("SELECT * FROM matches WHERE season=? ORDER BY date,id", year),
                "standings": self.rows("""SELECT * FROM standings WHERE season=?
                    ORDER BY points DESC,won DESC,net_run_rate DESC,team""", year),
                "awards": self.rows("SELECT * FROM awards WHERE season=? ORDER BY award", year)}

    def get_venue_profile(self, venue: str) -> list[dict[str, Any]]:
        return [row for row in self.rows("SELECT * FROM venue_stats WHERE venue IS NOT NULL ORDER BY season")
                if venue in {row["venue"], venue_id(row["venue"])}]

    def get_matchups(self, player_id: str, opponent: str | None = None) -> list[dict[str, Any]]:
        return self.rows("""SELECT * FROM matchups WHERE player_id=?
                            AND (? IS NULL OR opponent=?) ORDER BY season,balls DESC""",
                         player_id, opponent, opponent)

    def compare_players_across_seasons(self, player_ids: list[str]) -> list[dict[str, Any]]:
        return [self.get_player_history(pid) for pid in dict.fromkeys(player_ids)]
