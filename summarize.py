"""Count rows, chains, and promo share in the collected files."""

from __future__ import annotations

import csv
import gzip
import json
from collections import Counter
from pathlib import Path

from common import DATA


def scan(path: Path) -> dict:
    kinds = Counter()
    chains = Counter()
    countries = Counter()
    rows = 0
    with gzip.open(path, "rt", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        fields = reader.fieldnames or []
        for row in reader:
            rows += 1
            kinds[row.get("price_kind") or row.get("promo_text") and "promo" or "row"] += 1
            chains[row.get("chain") or row.get("chain_he") or ""] += 1
            countries[row.get("country") or path.parent.name] += 1
    top_chains = chains.most_common(12)
    return {
        "file": str(path.relative_to(DATA)),
        "bytes": path.stat().st_size,
        "rows": rows,
        "columns": fields,
        "countries": countries.most_common(),
        "price_kind": kinds.most_common(),
        "chains": len(chains),
        "top_chains": top_chains,
    }


def main() -> None:
    files = sorted(DATA.rglob("*.csv.gz"))
    reports = []
    for path in files:
        if path.name.endswith(".part"):
            continue
        print("scan", path, flush=True)
        reports.append(scan(path))
    out = DATA / "summary.json"
    out.write_text(json.dumps(reports, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(reports, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
