"""United Kingdom ONS shopping-prices comparison averages, 2018-2025."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import openpyxl

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

URL = (
    "https://www.ons.gov.uk/file?uri=/economy/inflationandpriceindices/adhocs/"
    "2724shoppingpricescomparisontooldatadownloadbeforethe2025update/datadownload1.xlsx"
)
TMP = Path(r"E:\grocery-tmp\uk_prices.xlsx")


def price_str(value) -> str:
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, datetime):
        return ""
    if isinstance(value, (int, float)):
        return f"{float(value):.4f}".rstrip("0").rstrip(".")
    text = str(value).strip().replace(",", "")
    if text.lower() in {"", "-", "na", ".", ".."}:
        return ""
    try:
        return f"{float(text):.4f}".rstrip("0").rstrip(".")
    except ValueError:
        return ""


def main() -> None:
    dest = DATA / "GB" / "average_prices.csv.gz"
    if done(dest):
        log_status("gb_skip", {})
        return
    response = session().get(URL, timeout=120)
    response.raise_for_status()
    if response.content[:2] != b"PK":
        raise RuntimeError("UK file is not xlsx")
    TMP.parent.mkdir(parents=True, exist_ok=True)
    TMP.write_bytes(response.content)
    book = openpyxl.load_workbook(TMP, read_only=True, data_only=True)
    meta = {}
    info = book["metadata"]
    header = None
    for index, row in enumerate(info.iter_rows(values_only=True)):
        if index == 0:
            header = [str(cell or "").strip() for cell in row]
            continue
        record = {header[col]: row[col] if col < len(row) else "" for col in range(len(header))}
        item_id = str(record.get("ITEM_ID") or "").strip()
        if item_id.endswith(".0"):
            item_id = item_id[:-2]
        meta[item_id] = record
    sheet = book["averageprice"]
    out = GzipCsv(dest, NORM_FIELDS)
    rows = 0
    try:
        dates = []
        for index, row in enumerate(sheet.iter_rows(values_only=True)):
            if index == 0:
                for cell in row[1:]:
                    if isinstance(cell, datetime):
                        dates.append(cell.strftime("%Y-%m-%d"))
                    else:
                        dates.append("")
                continue
            item_id = str(row[0] or "").strip()
            if item_id.endswith(".0"):
                item_id = item_id[:-2]
            record = meta.get(item_id, {})
            product = str(record.get("ITEM_DESC") or item_id).strip()
            category = str(record.get("Category1") or "").strip()
            unit = str(record.get("WEIGHT\\SIZE") or "").strip()
            for col, start in enumerate(dates, start=1):
                if not start or col >= len(row):
                    continue
                price = price_str(row[col])
                if not price:
                    continue
                item = blank()
                item.update(
                    {
                        "country": "GB",
                        "currency": "GBP",
                        "chain": "ONS",
                        "region": "United Kingdom",
                        "barcode": item_id,
                        "product": product,
                        "category": category,
                        "unit": unit,
                        "regular_price": price,
                        "promo_text": "shopping-prices",
                        "valid_from": start,
                        "price_kind": "weekly_observed",
                        "source": "ons",
                        "source_url": URL,
                    }
                )
                out.write(item)
                rows += 1
        out.close()
    except Exception:
        out.abort()
        raise
    finally:
        book.close()
    mark(dest)
    log_status("gb_done", {"rows": rows})


if __name__ == "__main__":
    main()
