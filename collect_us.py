"""United States average retail prices of fruit and vegetables.

USDA Economic Research Service publishes one national average price for
each product form. Cup-equivalent conversions are derived and not saved.
"""

from __future__ import annotations

import csv
import io

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

FILES = [
    "https://www.ers.usda.gov/media/6210/all-fruits-average-prices-csv-format.csv",
    "https://www.ers.usda.gov/media/6240/all-vegetables-average-prices-csv-format.csv",
]
MEAT = "https://www.ers.usda.gov/media/5024/retail-prices-for-beef-pork-poultry-cuts-eggs-and-dairy-products.csv"


def price_str(value: str) -> str:
    text = (value or "").strip().replace(",", "")
    if not text:
        return ""
    try:
        number = float(text)
    except ValueError:
        return ""
    if number <= 0:
        return ""
    return f"{number:.4f}".rstrip("0").rstrip(".")


def meat(http) -> None:
    dest = DATA / "US" / "retail_meat.csv.gz"
    if done(dest):
        log_status("us_meat_skip", {"path": str(dest)})
        return
    response = http.get(MEAT, timeout=40)
    response.raise_for_status()
    reader = csv.DictReader(io.StringIO(response.content.decode("utf-8-sig")))
    out = GzipCsv(dest, NORM_FIELDS)
    try:
        for row in reader:
            amount = price_str(row.get("Value", ""))
            product = " ".join((row.get("Data_Item") or "").split())
            year = (row.get("Year") or "").strip()
            month = (row.get("Month_Number") or "").strip()
            if not amount or not product or not year.isdigit() or not month.isdigit():
                continue
            item = blank()
            item.update(
                {
                    "country": "US",
                    "currency": "USD",
                    "chain": "USDA ERS",
                    "region": "United States",
                    "product": product,
                    "unit": (row.get("Units") or "").strip(),
                    "regular_price": amount,
                    "valid_from": f"{int(year):04d}-{int(month):02d}-01",
                    "price_kind": "weekly_observed",
                    "source": "ers",
                    "source_url": MEAT,
                }
            )
            out.write(item)
        out.close()
        mark(dest)
        log_status("us_meat_done", {"rows": out.rows})
    except Exception:
        out.abort()
        raise


def main() -> None:
    http = session()
    meat(http)
    dest = DATA / "US" / "produce_prices.csv.gz"
    if done(dest):
        log_status("us_skip", {"path": str(dest)})
        return
    http = session()
    out = GzipCsv(dest, NORM_FIELDS)
    try:
        for url in FILES:
            response = http.get(url, timeout=40)
            response.raise_for_status()
            reader = csv.DictReader(io.StringIO(response.content.decode("utf-8-sig")))
            for row in reader:
                product = (row.get("Fruit") or row.get("Vegetable") or "").strip()
                form = (row.get("Form") or "").strip()
                amount = price_str(row.get("AverageRetailPrice", ""))
                unit = (row.get("AverageRetailPriceUnitOfMeasure") or "").strip()
                if not product or not amount:
                    continue
                item = blank()
                item.update(
                    {
                        "country": "US",
                        "currency": "USD",
                        "chain": "USDA ERS",
                        "region": "United States",
                        "product": product,
                        "category": form,
                        "unit": unit,
                        "regular_price": amount,
                        "price_kind": "weekly_observed",
                        "source": "ers",
                        "source_url": url,
                    }
                )
                out.write(item)
        out.close()
        mark(dest)
        log_status("us_done", {"rows": out.rows})
    except Exception:
        out.abort()
        raise


if __name__ == "__main__":
    main()
