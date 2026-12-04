"""Azerbaijan average annual prices of consumer goods and paid services.

The State Statistical Committee publishes one workbook of item prices.
The other workbooks on the same page are price indexes and are not saved.
"""

from __future__ import annotations

import io
import re

import openpyxl

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

URLS = (
    "https://www.stat.gov.az/source/price_tarif/en/001_11en.xlsx",
    "https://www.stat.gov.az/source/price_tarif/az/001_11az.xlsx",
)
SAME_UNIT = {"-//-", "//", "—", "–", "―"}


def clean(value) -> str:
    return " ".join(str(value or "").split())


def price_str(value) -> str:
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, (int, float)):
        return f"{float(value):.4f}".rstrip("0").rstrip(".")
    text = clean(value).replace(",", ".")
    if text in {"", "-", ".", "..", "…"}:
        return ""
    try:
        return f"{float(text):.4f}".rstrip("0").rstrip(".")
    except ValueError:
        return ""


def workbook(http) -> tuple[str, bytes]:
    for url in URLS:
        response = http.get(url, timeout=40)
        if response.status_code == 200 and response.content[:2] == b"PK":
            return url, response.content
    raise RuntimeError("Azerbaijan average-price workbook was not found")


def main() -> None:
    dest = DATA / "AZ" / "average_prices.csv.gz"
    if done(dest):
        log_status("az_skip", {})
        return
    http = session()
    url, content = workbook(http)
    book = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    out = GzipCsv(dest, NORM_FIELDS)
    written = 0
    try:
        sheet = book.worksheets[0]
        loaded = list(sheet.iter_rows(values_only=True))
        header_at = None
        years = {}
        for index, row in enumerate(loaded[:8]):
            found = {}
            for col, cell in enumerate(row):
                text = clean(cell)
                if re.fullmatch(r"20\d{2}", text):
                    found[col] = text
            if len(found) >= 3:
                header_at = index
                years = found
                break
        if header_at is None:
            raise RuntimeError("no year header")
        unit = ""
        category = ""
        for row in loaded[header_at + 1 :]:
            product = clean(row[1] if len(row) > 1 else "")
            raw_unit = clean(row[2] if len(row) > 2 else "")
            if raw_unit and raw_unit not in SAME_UNIT and raw_unit != "-":
                unit = raw_unit
            priced = []
            for col, year in years.items():
                price = price_str(row[col] if col < len(row) else None)
                if price:
                    priced.append((year, price))
            if product and not priced and raw_unit in {"", "-"}:
                category = product
                continue
            if not product:
                continue
            for year, price in priced:
                item = blank()
                item.update(
                    {
                        "country": "AZ",
                        "currency": "AZN",
                        "chain": "State Statistical Committee",
                        "region": "Azerbaijan",
                        "product": product,
                        "category": category,
                        "unit": unit,
                        "regular_price": price,
                        "promo_text": "annual average",
                        "valid_from": f"{year}-01-01",
                        "price_kind": "weekly_observed",
                        "source": "statgovaz",
                        "source_url": url,
                    }
                )
                out.write(item)
                written += 1
        out.close()
    except Exception:
        out.abort()
        raise
    finally:
        book.close()
    mark(dest)
    log_status("az_done", {"rows": written, "years": sorted(years.values())})


if __name__ == "__main__":
    main()
