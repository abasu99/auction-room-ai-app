from pathlib import Path

from backend.app.data.store import ROOT, connect
from backend.app.history.store import ingest_history


def test_import_is_idempotent(tmp_path: Path) -> None:
    path = tmp_path / "history.sqlite"
    match = ROOT / "data/sample/1426312.json"
    assert ingest_history(path, match, (2024,)) == {2024: 1}
    assert ingest_history(path, match, (2024,)) == {2024: 1}
    with connect(path) as db:
        assert db.execute("SELECT count(*) FROM matches").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM innings").fetchone()[0] == 2
        assert db.execute("SELECT count(*) FROM deliveries WHERE non_striker IS NULL").fetchone()[0] == 0
