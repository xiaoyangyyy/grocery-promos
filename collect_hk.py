"""Hong Kong average wholesale prices of fresh food.

The Agriculture, Fisheries and Conservation Department publishes the
current morning prices in Hong Kong dollars. The Census and Statistics
web-table links return an HTML page, so those are not saved.
"""

from __future__ import annotations

import csv
import io
from datetime import datetime

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

URL = "https://www.afcd.gov.hk/english/agriculture/agr_fresh/files/Wholesale_Prices.csv"


def clean(value: str) -> str:
    return " ".join((value or "").split())


def price_str(value: str) -> str:
    text = clean(value).replace(",", "")
    if text in {"", "-", ".", "..", "–"}:
        return ""
    try:
        number = float(text)
    except ValueError:
        return ""
    if number <= 0:
        return ""
    return f"{number:.4f}".rstrip("0").rstrip(".")


def day(value: str) -> str:
    text = clean(value)
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


def main() -> None:
    dest = DATA / "HK" / "wholesale_prices.csv.gz"
    if done(dest):
        log_status("hk_skip", {"path": str(dest)})
        return
    http = session()
    response = http.get(URL, timeout=40)
    response.raise_for_status()
    rows = list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))
    out = GzipCsv(dest, NORM_FIELDS)
    try:
        for row in rows:
            kind = clean(row.get("ENGLISH CATEGORY", ""))
            if "price" not in kind.lower():
                continue
            product = clean(row.get("FOOD TYPE", ""))
            amount = price_str(row.get("PRICE (THIS MORNING)", ""))
            if not product or not amount or product.upper() == "FOOD TYPE":
                continue
            updated = day(row.get("Last Revision Date", ""))
            item = blank()
            item.update(
                {
                    "country": "HK",
                    "currency": "HKD",
                    "chain": clean(row.get("PROVIDED BY", "")) or "AFCD",
                    "region": "Hong Kong",
                    "product": product,
                    "category": clean(row.get("FRESH FOOD CATEGORY", "")),
                    "unit": clean(row.get("UNIT", "")),
                    "regular_price": amount,
                    "promo_text": clean(row.get("INTAKE DATE", "")),
                    "valid_from": updated,
                    "price_kind": "weekly_observed",
                    "source": "afcd",
                    "source_url": URL,
                }
            )
            out.write(item)
        if out.rows == 0:
            raise RuntimeError("no prices")
        out.close()
        mark(dest)
        log_status("hk_done", {"rows": out.rows})
    except Exception:
        out.abort()
        raise


if __name__ == "__main__":
    main()
