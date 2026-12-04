"""Saudi Arabia GASTAT average prices of goods and services, October 2026 release.

The workbook publishes the current month, the previous month, and the same month a year earlier.
"""

from __future__ import annotations

from pathlib import Path

import openpyxl

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

URL = (
    "https://stats.gov.sa/documents/20117/2435267/"
    "APGSTables-Oct2026-AR-EN+%282%29.xlsx/"
    "5f7ecf43-d795-696e-c356-f83494cff0ee?t=1794210457707"
)
TMP = Path(r"E:\grocery-tmp\sa_oct.xlsx")
MONTHS = {
    "Jan": "01",
    "Feb": "02",
    "Mar": "03",
    "Apr": "04",
    "May": "05",
    "Jun": "06",
    "Jul": "07",
    "Aug": "08",
    "Sep": "09",
    "Oct": "10",
    "Nov": "11",
    "Dec": "12",
}


def price_str(value) -> str:
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, (int, float)):
        return f"{float(value):.4f}".rstrip("0").rstrip(".")
    text = str(value).strip().replace(",", "")
    if text in {"", "-", "."}:
        return ""
    try:
        return f"{float(text):.4f}".rstrip("0").rstrip(".")
    except ValueError:
        return ""


def main() -> None:
    dest = DATA / "SA" / "average_prices.csv.gz"
    if done(dest):
        log_status("sa_skip", {})
        return
    response = session().get(URL, timeout=90)
    response.raise_for_status()
    if response.content[:2] != b"PK":
        raise RuntimeError("SA file is not xlsx")
    TMP.parent.mkdir(parents=True, exist_ok=True)
    TMP.write_bytes(response.content)
    book = openpyxl.load_workbook(TMP, read_only=True, data_only=True)
    sheet = book["1"]
    rows = list(sheet.iter_rows(values_only=True))
    book.close()
    dates = []
    for col in range(3, 6):
        month = str(rows[5][col] or "").strip()
        year = str(rows[6][col] or "").strip()
        if year.endswith(".0"):
            year = year[:-2]
        dates.append(f"{year}-{MONTHS[month]}-01" if month in MONTHS and year.isdigit() else "")
    out = GzipCsv(dest, NORM_FIELDS)
    category = ""
    try:
        for row in rows[7:]:
            english = str(row[9] or "").strip() if len(row) > 9 else ""
            unit = str(row[8] or "").strip() if len(row) > 8 else ""
            arabic = str(row[1] or "").strip() if len(row) > 1 else ""
            if not english:
                if arabic and not price_str(row[3] if len(row) > 3 else None):
                    category = arabic
                continue
            for col, start in enumerate(dates, start=3):
                price = price_str(row[col] if col < len(row) else None)
                if not start or not price:
                    continue
                item = blank()
                item.update(
                    {
                        "country": "SA",
                        "currency": "SAR",
                        "chain": "GASTAT",
                        "region": "Saudi Arabia",
                        "product": english,
                        "category": category,
                        "unit": unit,
                        "regular_price": price,
                        "promo_text": "APGS",
                        "valid_from": start,
                        "price_kind": "weekly_observed",
                        "source": "gastat",
                        "source_url": URL,
                    }
                )
                out.write(item)
        out.close()
    except Exception:
        out.abort()
        raise
    mark(dest)
    log_status("sa_done", {"rows": out.rows})


if __name__ == "__main__":
    main()
