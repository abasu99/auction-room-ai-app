"""Load a Cricsheet directory, JSON file or ZIP and rebuild phase statistics."""

import argparse
import logging
from pathlib import Path

from backend.app.data.store import ROOT, ingest
from backend.app.history.store import HISTORY, ingest_history, seasons
from backend.app.history.derive import derive
from backend.app.history.supplement import DATA, load_reserves, load_supplements


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", nargs="?", type=Path, default=ROOT / "data/sample")
    parser.add_argument("--db", type=Path, default=ROOT / "var/stats.sqlite")
    parser.add_argument("--pool", type=Path, default=ROOT / "data/auction_pool.csv")
    parser.add_argument("--history", action="store_true")
    parser.add_argument("--history-db", type=Path, default=HISTORY)
    parser.add_argument("--supplements", type=Path, default=DATA)
    args = parser.parse_args()
    if args.history:
        logging.basicConfig(level=logging.INFO)
        ingest_history(args.history_db, args.source)
        load_supplements(args.history_db, args.supplements, seasons())
        load_reserves(args.history_db, args.pool)
        derive(args.history_db)
    else:
        ingest(args.db, args.source, args.pool)


if __name__ == "__main__":
    main()
