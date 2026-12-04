"""Build the historical database from local, attributed inputs."""

from pathlib import Path

from backend.app.history.derive import derive
from backend.app.history.store import ingest_history, seasons
from backend.app.history.supplement import DATA, load_reserves, load_supplements

BUNDLED_ARCHIVE = DATA / "ipl-2022-2026.zip"


def build_history(path: Path, source: Path) -> None:
    years = seasons()
    ingest_history(path, source, years)
    load_supplements(path, DATA, years)
    load_reserves(path)
    derive(path)
