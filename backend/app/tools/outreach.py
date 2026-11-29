import json
from pathlib import Path
from typing import Any, Protocol

from backend.app.data.store import connect


class CalendarTool(Protocol):
    def schedule(self, key: str, draft: dict[str, Any]) -> str: ...


class MockCalendar:
    def __init__(self, path: Path) -> None:
        self.path = path

    def schedule(self, key: str, draft: dict[str, Any]) -> str:
        with connect(self.path) as db:
            db.execute("CREATE TABLE IF NOT EXISTS outreach(id TEXT PRIMARY KEY,draft TEXT)")
            db.execute("INSERT OR IGNORE INTO outreach VALUES (?,?)", (key, json.dumps(draft)))
        return f"mock:{key}"
