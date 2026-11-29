"""Load a Cricsheet directory, JSON file or ZIP and rebuild phase statistics."""

import argparse
from pathlib import Path

from backend.app.data.store import ROOT, ingest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", nargs="?", type=Path, default=ROOT / "data/sample")
    parser.add_argument("--db", type=Path, default=ROOT / "var/stats.sqlite")
    parser.add_argument("--pool", type=Path, default=ROOT / "data/auction_pool.csv")
    args = parser.parse_args()
    ingest(args.db, args.source, args.pool)


if __name__ == "__main__":
    main()
