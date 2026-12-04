"""Download the IPL archive from Cricsheet's published URL."""

import argparse
import json
from datetime import UTC, datetime
import shutil
from pathlib import Path
from urllib.request import urlopen

URL = "https://cricsheet.org/downloads/ipl_json.zip"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", type=Path, default=Path("var/ipl_json.zip"))
    output = parser.parse_args().output
    output.parent.mkdir(parents=True, exist_ok=True)
    partial = output.with_suffix(".partial")
    try:
        with urlopen(URL, timeout=60) as response, partial.open("wb") as target:
            shutil.copyfileobj(response, target)
        partial.replace(output)
        output.with_suffix(output.suffix + ".source.json").write_text(json.dumps({
            "source": "Cricsheet", "source_url": URL,
            "retrieved_at": datetime.now(UTC).date().isoformat(), "synthetic": False,
        }) + "\n")
    finally:
        partial.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
