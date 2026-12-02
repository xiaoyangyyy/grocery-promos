"""Canada average retail prices, Statistics Canada table 18-10-0002."""

import io
import zipfile

import requests

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

URL = "https://www150.statcan.gc.ca/n1/tbl/csv/18100002-eng.zip"


def collect_ca(s: requests.Session) -> None:
    dest = DATA / "CA" / "retail_prices.csv.gz"
    if done(dest):
        log_status("ca_skip", {"path": str(dest)})
        return
    raw = s.get(URL, timeout=60)
    raw.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(raw.content)) as zf:
        name = next(item for item in zf.namelist() if item.lower().endswith(".csv") and "meta" not in item.lower())
        text = zf.read(name).decode("utf-8-sig")
    import csv

    writer = GzipCsv(dest, NORM_FIELDS)
    try:
        for row in csv.DictReader(io.StringIO(text)):
            price = (row.get("VALUE") or "").strip()
            product = (row.get("Products") or "").strip()
            if not price or not product:
                continue
            out = blank()
            out.update(
                {
                    "country": "CA",
                    "currency": "CAD",
                    "chain": "Statistics Canada",
                    "region": (row.get("GEO") or "").strip(),
                    "product": product,
                    "unit": (row.get("UOM") or "").strip(),
                    "regular_price": price,
                    "valid_from": (row.get("REF_DATE") or "").strip(),
                    "price_kind": "weekly_observed",
                    "source": "statcan",
                    "source_url": URL,
                }
            )
            writer.write(out)
    except Exception:
        writer.abort()
        raise
    writer.close()
    mark(dest)
    log_status("ca_done", {"rows": writer.rows, "path": str(dest)})


def main() -> None:
    collect_ca(session())


if __name__ == "__main__":
    main()
