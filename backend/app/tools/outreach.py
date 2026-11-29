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


class GoogleCalendar:
    """Schedules a private calendar hold using an externally refreshed access token."""

    def __init__(self, calendar_id: str, access_token: str) -> None:
        self.calendar_id = calendar_id
        self.access_token = access_token

    def schedule(self, key: str, draft: dict[str, Any]) -> str:
        from datetime import UTC, datetime, timedelta
        from hashlib import sha256
        from urllib.parse import quote

        import httpx

        from backend.app.core.llm import retry

        start = (datetime.now(UTC) + timedelta(days=2)).replace(
            hour=11, minute=0, second=0, microsecond=0,
        )
        event_id = sha256(key.encode()).hexdigest()

        def create() -> httpx.Response:
            response = httpx.post(
                f"https://www.googleapis.com/calendar/v3/calendars/{quote(self.calendar_id, safe='')}/events",
                headers={"Authorization": f"Bearer {self.access_token}"},
                params={"sendUpdates": "none"},
                json={"id": event_id, "summary": draft["subject"], "description": draft["body"],
                      "start": {"dateTime": start.isoformat()},
                      "end": {"dateTime": (start + timedelta(minutes=30)).isoformat()}},
                timeout=10,
            )
            if response.status_code != 409:
                response.raise_for_status()
            return response

        retry(create)
        return f"calendar:{event_id}"
