"""New Zealand Stats NZ selected monthly weighted average food prices, 2006-2023."""

from __future__ import annotations

import csv
import io
import re

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

URL = (
    "https://www.stats.govt.nz/assets/Uploads/Food-price-index/"
    "Food-price-index-September-2023/Download-data/"
    "food-price-index-september-2023-weighted-average-prices.csv"
)


def split_unit(name: str) -> tuple[str, str]:
    if "," not in name:
        return name, ""
    product, unit = name.rsplit(",", 1)
    if re.search(r"\d", unit):
        return product.strip(), unit.strip()
    return name, ""


def main() -> None:
    dest = DATA / "NZ" / "food_prices.csv.gz"
    if done(dest):
        log_status("nz_skip", {})
        return
    response = session().get(URL, timeout=120)
    response.raise_for_status()
    if not response.content.startswith(b"Series_reference"):
        raise RuntimeError("NZ file is not the price CSV")
    reader = csv.DictReader(io.StringIO(response.content.decode("utf-8-sig")))
    out = GzipCsv(dest, NORM_FIELDS)
    try:
        for row in reader:
            if (row.get("UNITS") or "").lower() != "dollars":
                continue
            text = (row.get("Data_value") or "").strip()
            if not text:
                continue
            try:
                price = f"{float(text):.4f}".rstrip("0").rstrip(".")
            except ValueError:
                continue
            period = (row.get("Period") or "").strip()
            matched = re.fullmatch(r"(\d{4})\.(\d{2})", period)
            if not matched:
                continue
            product, unit = split_unit(row.get("Series_title_1") or "")
            item = blank()
            item.update(
                {
                    "country": "NZ",
                    "currency": "NZD",
                    "chain": "Stats NZ",
                    "region": "New Zealand",
                    "barcode": row.get("Series_reference") or "",
                    "product": product,
                    "unit": unit,
                    "regular_price": price,
                    "promo_text": "weighted average",
                    "valid_from": f"{matched.group(1)}-{matched.group(2)}-01",
                    "price_kind": "weekly_observed",
                    "source": "statsnz",
                    "source_url": URL,
                }
            )
            out.write(item)
        out.close()
    except Exception:
        out.abort()
        raise
    mark(dest)
    log_status("nz_done", {"rows": out.rows})


if __name__ == "__main__":
    main()
