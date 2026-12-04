"""Vanuatu market-survey average prices.

The national statistics office workbook has one table of weighted
average prices per kilogram in vatu. Quantity and index tables are skipped.
"""

from __future__ import annotations

import io
import re
from calendar import monthrange

import openpyxl

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

URL = (
    "https://vnso.gov.vu/images/Public_Documents/Statistics_by_Topic/Economics/"
    "Market%20Survey/ms_2026/jun_2026/MS_Tables%201-6_June_qtr_26.xlsx"
)
MONTHS = {
    "JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
    "JUL": 7, "AUG": 8, "SEP": 9, "SEPT": 9, "OCT": 10, "NOV": 11, "DEC": 12,
}
QUARTER_START = {3: 1, 6: 4, 9: 7, 12: 10}


def price_str(value) -> str:
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, (int, float)):
        if float(value) <= 0:
            return ""
        return f"{float(value):.4f}".rstrip("0").rstrip(".")
    text = " ".join(str(value).split())
    if text in {"", "-", ".", "..", "#DIV/0!", "#N/A"}:
        return ""
    try:
        number = float(text.replace(",", ""))
    except ValueError:
        return ""
    if number <= 0:
        return ""
    return f"{number:.4f}".rstrip("0").rstrip(".")


def period_of(label) -> tuple[str, str]:
    raw = str(label or "")
    if "%" in raw or "chng" in raw.lower():
        return "", ""
    text = "".join(raw.upper().split()).replace(".", "")
    if text in {"2016AVE", "2016AVERAGE"}:
        return "2016-01-01", "2016-12-31"
    match = re.fullmatch(r"(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|SEPT|OCT|NOV|DEC)(\d{2})AV", text)
    if not match:
        return "", ""
    month = MONTHS[match.group(1)]
    year = 2000 + int(match.group(2))
    start_month = QUARTER_START.get(month, month)
    last = monthrange(year, month)[1]
    return f"{year}-{start_month:02d}-01", f"{year}-{month:02d}-{last:02d}"


def main() -> None:
    dest = DATA / "VU" / "market_prices.csv.gz"
    if done(dest):
        log_status("vu_skip", {"path": str(dest)})
        return
    http = session()
    response = http.get(URL, timeout=40)
    response.raise_for_status()
    wb = openpyxl.load_workbook(io.BytesIO(response.content), read_only=True, data_only=True)
    out = GzipCsv(dest, NORM_FIELDS)
    try:
        for name in wb.sheetnames:
            rows = list(wb[name].iter_rows(values_only=True))
            for index, row in enumerate(rows):
                title = " ".join("" if cell is None else str(cell) for cell in row)
                if "Average Price" not in title or "Kilogram" not in title:
                    continue
                header_i = next(
                    i for i in range(index, min(index + 6, len(rows)))
                    if any(str(cell or "").strip().upper() == "PRODUCE" for cell in rows[i])
                )
                header = rows[header_i]
                product_col = next(
                    i for i, cell in enumerate(header) if str(cell or "").strip().upper() == "PRODUCE"
                )
                for data in rows[header_i + 1 :]:
                    product = " ".join(str(data[product_col] or "").split()) if product_col < len(data) else ""
                    if not product:
                        break
                    if product.isupper():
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
                                "country": "VU",
                                "currency": "VUV",
                                "chain": "Vanuatu National Statistics Office",
                                "region": "Vanuatu",
                                "product": product,
                                "unit": "1 kg",
                                "regular_price": amount,
                                "valid_from": start,
                                "valid_to": end,
                                "price_kind": "weekly_observed",
                                "source": "vnso",
                                "source_url": URL,
                            }
                        )
                        out.write(item)
        wb.close()
        if out.rows == 0:
            raise RuntimeError("no prices")
        out.close()
        mark(dest)
        log_status("vu_done", {"rows": out.rows})
    except Exception:
        out.abort()
        raise


if __name__ == "__main__":
    main()
