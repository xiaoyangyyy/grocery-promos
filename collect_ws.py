"""Samoa local-market average prices.

The Bureau of Statistics monthly workbook includes a table of weighted
average prices per kilogram in tala. Quantity and index tables are skipped.
"""

from __future__ import annotations

import io
import re
import time
from calendar import monthrange
from datetime import datetime

import openpyxl

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

MONTHS = {
    "JAN": 1,
    "FEB": 2,
    "MAR": 3,
    "APR": 4,
    "MAY": 5,
    "JUN": 6,
    "JUL": 7,
    "AUG": 8,
    "SEP": 9,
    "SEPT": 9,
    "OCT": 10,
    "NOV": 11,
    "DEC": 12,
}
NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sept", "Oct", "Nov", "Dec"]


def price_str(value) -> str:
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, (int, float)):
        if float(value) <= 0:
            return ""
        return f"{float(value):.4f}".rstrip("0").rstrip(".")
    text = " ".join(str(value).split())
    if text in {"", "-", ".", "..", "#DIV/0!", "#N/A", "#VALUE!"}:
        return ""
    try:
        number = float(text.replace(",", ""))
    except ValueError:
        return ""
    if number <= 0:
        return ""
    return f"{number:.4f}".rstrip("0").rstrip(".")


def period_of(label) -> tuple[str, str]:
    text = "".join(str(label or "").upper().split()).replace(".", "")
    if text in {"2014AVE", "2014AVERAGE"}:
        return "2014-01-01", "2014-12-31"
    match = re.fullmatch(r"(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|SEPT|OCT|NOV|DEC)(\d{2})AV", text)
    if not match:
        return "", ""
    month = MONTHS[match.group(1)]
    year = 2000 + int(match.group(2))
    last = monthrange(year, month)[1]
    return f"{year}-{month:02d}-01", f"{year}-{month:02d}-{last:02d}"


def price_rows(content: bytes, url: str) -> list[dict]:
    wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    found = []
    for name in wb.sheetnames:
        rows = list(wb[name].iter_rows(values_only=True))
        for index, row in enumerate(rows):
            title = " ".join("" if cell is None else str(cell) for cell in row)
            if "Average Price" not in title or "Kilogram" not in title:
                continue
            header_i = next(
                (i for i in range(index, min(index + 6, len(rows))) if any(
                    str(cell or "").strip().upper() == "PRODUCE" for cell in rows[i]
                )),
                -1,
            )
            if header_i < 0:
                continue
            header = rows[header_i]
            product_col = next(i for i, cell in enumerate(header) if str(cell or "").strip().upper() == "PRODUCE")
            for data in rows[header_i + 1 :]:
                product = " ".join(str(data[product_col] or "").split()) if product_col < len(data) else ""
                if not product or product.upper() == "PRODUCE":
                    if found:
                        break
                    continue
                for col, label in enumerate(header):
                    if col == product_col or col >= len(data):
                        continue
                    start, end = period_of(label)
                    amount = price_str(data[col])
                    if not start or not amount:
                        continue
                    item = blank()
                    item.update(
                        {
                            "country": "WS",
                            "currency": "WST",
                            "chain": "Samoa Bureau of Statistics",
                            "region": "Samoa",
                            "product": product,
                            "unit": "1 kg",
                            "regular_price": amount,
                            "valid_from": start,
                            "valid_to": end,
                            "price_kind": "weekly_observed",
                            "source": "sbs",
                            "source_url": url,
                        }
                    )
                    found.append(item)
    wb.close()
    return found


def urls(http) -> list[str]:
    known = [
        "https://www.sbs.gov.ws/documents/economics/Local_Market_Survey/2026/09_Sept_tables.xlsx",
        "https://www.sbs.gov.ws/documents/economics/Local_Market_Survey/2026/10_Oct_tables.xlsx",
    ]
    found = []
    for url in known:
        try:
            response = http.get(url, timeout=40)
        except Exception as exc:
            log_status("ws_miss", {"url": url, "error": type(exc).__name__})
            continue
        if response.status_code == 200 and response.content[:2] == b"PK":
            found.append((url, response.content))
        time.sleep(0.5)
    return found


def main() -> None:
    dest = DATA / "WS" / "market_prices.csv.gz"
    if done(dest):
        log_status("ws_skip", {"path": str(dest)})
        return
    http = session()
    files = urls(http)
    log_status("ws_files", {"count": len(files)})
    if not files:
        raise RuntimeError("no Samoa market workbooks")
    chosen = {}
    for url, content in files:
        rows = price_rows(content, url)
        for item in rows:
            chosen[(item["product"], item["valid_from"])] = item
        log_status("ws_file", {"url": url.split("/")[-2] + "/" + url.split("/")[-1], "rows": len(rows)})
        time.sleep(0.3)
    out = GzipCsv(dest, NORM_FIELDS)
    try:
        for item in chosen.values():
            out.write(item)
        if out.rows == 0:
            raise RuntimeError("no prices")
        out.close()
        mark(dest)
        log_status("ws_done", {"rows": out.rows, "files": len(files)})
    except Exception:
        out.abort()
        raise


if __name__ == "__main__":
    main()
