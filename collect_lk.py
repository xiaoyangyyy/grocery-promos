"""Sri Lanka weekly retail prices of food in Colombo District markets.

The Department of Census and Statistics publishes the series as a data
script used by its weekly price dashboard. Values are rupees, not an index.
"""

from __future__ import annotations

import calendar
import json
import re
from datetime import datetime, timedelta

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

URL = "https://www.statistics.gov.lk/DashBoard/Prices/Prices_Data.php"
MONTHS = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}


def js_array(text: str, name: str):
    token = f"var {name}="
    start = text.find(token)
    if start < 0:
        raise RuntimeError(f"missing {name}")
    start = text.find("[", start)
    end = text.find("];", start)
    blob = text[start : end + 1].replace(":''", ':""')
    return json.loads(blob)


def week_start(label: str) -> str:
    match = re.fullmatch(r"W(\d+)\.([A-Za-z]+)\.(\d{4})", label.strip())
    if not match:
        return ""
    week = int(match.group(1))
    month = MONTHS.get(match.group(2).lower()[:3], 0)
    year = int(match.group(3))
    if not month or week < 1 or week > 5:
        return ""
    last = calendar.monthrange(year, month)[1]
    day = min(1 + (week - 1) * 7, last)
    return datetime(year, month, day).strftime("%Y-%m-%d")


def price_str(value) -> str:
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, (int, float)):
        if float(value) <= 0:
            return ""
        return f"{float(value):.4f}".rstrip("0").rstrip(".")
    text = str(value).strip().replace(",", "")
    if text in {"", "-", ".", ".."}:
        return ""
    try:
        number = float(text)
    except ValueError:
        return ""
    if number <= 0:
        return ""
    return f"{number:.4f}".rstrip("0").rstrip(".")


def unit_of(name: str) -> str:
    match = re.search(r"(\d+(?:\.\d+)?\s*(?:kg|g|l|ml))\s*$", name, re.I)
    if not match:
        return ""
    return re.sub(r"\s+", " ", match.group(1).lower())


def main() -> None:
    dest = DATA / "LK" / "weekly_prices.csv.gz"
    if done(dest):
        log_status("lk_skip", {"path": str(dest)})
        return
    http = session()
    text = http.get(URL, timeout=60).text
    products = {row["product"]: row for row in js_array(text, "pip")}
    weeks = js_array(text, "prices")
    out = GzipCsv(dest, NORM_FIELDS)
    try:
        for week in weeks:
            start = week_start(str(week.get("Date", "")))
            if not start:
                continue
            end = (datetime.strptime(start, "%Y-%m-%d") + timedelta(days=6)).strftime("%Y-%m-%d")
            for code, meta in products.items():
                amount = price_str(week.get(code))
                if not amount:
                    continue
                name = " ".join(str(meta.get("name", code)).split())
                item = blank()
                item.update(
                    {
                        "country": "LK",
                        "currency": "LKR",
                        "chain": "Department of Census and Statistics",
                        "region": "Colombo District",
                        "barcode": code,
                        "product": name,
                        "category": " ".join(str(meta.get("category", "")).split()),
                        "unit": unit_of(name),
                        "regular_price": amount,
                        "valid_from": start,
                        "valid_to": end,
                        "price_kind": "weekly_observed",
                        "source": "dcs",
                        "source_url": URL,
                    }
                )
                out.write(item)
        out.close()
        mark(dest)
        log_status("lk_done", {"rows": out.rows, "products": len(products), "weeks": len(weeks)})
    except Exception:
        out.abort()
        raise


if __name__ == "__main__":
    main()
