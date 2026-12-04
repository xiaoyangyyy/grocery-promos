"""United States weekly retail gasoline and diesel prices by region.

EIA publishes the full history as Excel workbooks. Empty cells are weeks
before that region was published.
"""

from __future__ import annotations

import re

import xlrd

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

FILES = [
    ("https://www.eia.gov/petroleum/gasdiesel/xls/pswrgvwall.xls", "gasoline"),
    ("https://www.eia.gov/petroleum/gasdiesel/xls/psw18vwall.xls", "diesel"),
]


def region_of(header: str) -> str:
    text = " ".join(header.split())
    text = re.sub(r"^Weekly\s+", "", text)
    text = re.split(
        r"\s+(?:Regular|Midgrade|Premium|No 2|All Grades|Reformulated|Conventional|Diesel)\b",
        text,
        maxsplit=1,
    )[0]
    return text.strip() or "United States"


def product_of(banner: str, kind: str) -> str:
    label = banner.split(":", 1)[-1].strip() if ":" in banner else banner.strip()
    label = " ".join(label.split())
    if kind == "diesel":
        return label or "No 2 diesel"
    if "gasoline" not in label.lower():
        label = f"{label} gasoline".strip()
    return label


def price_str(value) -> str:
    if value in ("", None):
        return ""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return ""
    if number <= 0:
        return ""
    return f"{number:.4f}".rstrip("0").rstrip(".")


def main() -> None:
    dest = DATA / "US" / "fuel_prices.csv.gz"
    if done(dest):
        log_status("us_eia_skip", {})
        return
    http = session()
    out = GzipCsv(dest, NORM_FIELDS)
    try:
        for url, kind in FILES:
            response = http.get(url, timeout=90)
            response.raise_for_status()
            book = xlrd.open_workbook(file_contents=response.content)
            for sheet in book.sheets():
                if sheet.nrows < 4 or str(sheet.cell_value(2, 0)).strip() != "Date":
                    continue
                banner = str(sheet.cell_value(0, 1))
                product = product_of(banner, kind)
                for col in range(1, sheet.ncols):
                    header = str(sheet.cell_value(2, col)).strip()
                    if "price" not in header.lower():
                        continue
                    region = region_of(header)
                    for row_index in range(3, sheet.nrows):
                        amount = price_str(sheet.cell_value(row_index, col))
                        raw_date = sheet.cell_value(row_index, 0)
                        if not amount or raw_date in ("", None):
                            continue
                        when = xlrd.xldate_as_datetime(raw_date, book.datemode).date().isoformat()
                        item = blank()
                        item.update(
                            {
                                "country": "US",
                                "currency": "USD",
                                "chain": "EIA",
                                "region": region,
                                "product": product,
                                "unit": "1 gallon",
                                "regular_price": amount,
                                "valid_from": when,
                                "price_kind": "shelf",
                                "source": "eia",
                                "source_url": url,
                            }
                        )
                        out.write(item)
        if out.rows == 0:
            raise RuntimeError("no EIA rows")
        out.close()
        mark(dest)
        log_status("us_eia_done", {"rows": out.rows})
    except Exception:
        out.abort()
        raise


if __name__ == "__main__":
    main()
