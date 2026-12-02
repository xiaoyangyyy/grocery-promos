"""Shared CSV.gz writer and run log."""

from __future__ import annotations

import csv
import gzip
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
DATA.mkdir(parents=True, exist_ok=True)

NORM_FIELDS = [
    "country",
    "currency",
    "chain",
    "store_id",
    "store_name",
    "region",
    "barcode",
    "product",
    "brand",
    "category",
    "unit",
    "regular_price",
    "promo_price",
    "price_min",
    "price_max",
    "promo_text",
    "valid_from",
    "valid_to",
    "price_kind",
    "source",
    "source_url",
]


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class GzipCsv:
    def __init__(self, path: Path, fieldnames: list[str]):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.part = path.with_suffix(path.suffix + ".part")
        self._fh = gzip.open(self.part, "wt", encoding="utf-8", newline="")
        self._writer = csv.DictWriter(self._fh, fieldnames=fieldnames, extrasaction="ignore")
        self._writer.writeheader()
        self.rows = 0

    def write(self, row: dict) -> None:
        self._writer.writerow(row)
        self.rows += 1

    def close(self) -> None:
        self._fh.close()
        self.part.replace(self.path)

    def abort(self) -> None:
        try:
            self._fh.close()
        except Exception:
            pass
        try:
            self.part.unlink(missing_ok=True)
        except OSError:
            pass


def log_status(name: str, payload: dict) -> None:
    path = DATA / "status.jsonl"
    payload = {"step": name, "at": utc_now(), **payload}
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, ensure_ascii=False) + "\n")
    print(json.dumps(payload, ensure_ascii=False), flush=True)
