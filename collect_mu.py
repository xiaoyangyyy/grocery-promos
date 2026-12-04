"""Mauritius average retail prices of selected commodities.

Statistics Mauritius publishes one workbook of monthly prices in rupees.
"""

from __future__ import annotations

import io
from datetime import datetime

import openpyxl

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

URL = "https://statsmauritius.govmu.org/Documents/Statistics/By_Subject/CPI/Avg_Price_Sel_Comm_Oct26_101126.xlsx"


def clean(value) -> str:
    return " ".join(str(value or "").split())


def price_str(value) -> str:
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, (int, float)):
        return f"{float(value):.4f}".rstrip("0").rstrip(".")
    text = clean(value).replace(",", "")
    if text in {"", "-", ".", "..", "…"}:
        return ""
    try:
        return f"{float(text):.4f}".rstrip("0").rstrip(".")
    except ValueError:
        return ""


def month_of(value) -> str:
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d")
    text = clean(value)
    if len(text) >= 10 and text[4] == "-" and text[7] == "-":
        return text[:10]
    return ""


def main() -> None:
    dest = DATA / "MU" / "retail_prices.csv.gz"
    if done(dest):
        log_status("mu_skip", {})
        return
    http = session()
    response = http.get(URL, timeout=60)
    response.raise_for_status()
    book = openpyxl.load_workbook(io.BytesIO(response.content), read_only=True, data_only=True)
    out = GzipCsv(dest, NORM_FIELDS)
    written = 0
    months = []
    try:
        sheet = book.worksheets[0]
        loaded = list(sheet.iter_rows(values_only=True))
        header_at = None
        for index, row in enumerate(loaded[:6]):
            if any(isinstance(cell, datetime) for cell in row):
                header_at = index
                break
        if header_at is None:
            raise RuntimeError("no month header")
        header = loaded[header_at]
        months = [(col, month_of(cell)) for col, cell in enumerate(header) if month_of(cell)]
        category = ""
        for row in loaded[header_at + 1 :]:
            product = clean(row[0] if row else "")
            unit = clean(row[1] if len(row) > 1 else "")
            if not product:
                continue
            priced = []
            for col, start in months:
                price = price_str(row[col] if col < len(row) else None)
                if price:
                    priced.append((start, price))
            if not priced:
                category = product
                continue
            for start, price in priced:
                item = blank()
                item.update(
                    {
                        "country": "MU",
                        "currency": "MUR",
                        "chain": "Statistics Mauritius",
                        "region": "Mauritius",
                        "product": product,
                        "category": category,
                        "unit": unit,
                        "regular_price": price,
                        "valid_from": start,
                        "price_kind": "weekly_observed",
                        "source": "statsmauritius",
                        "source_url": URL,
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
    log_status("mu_done", {"rows": written, "months": len(months)})


if __name__ == "__main__":
    main()
