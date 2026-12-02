"""Switzerland BFS average prices.

Food is the current-month survey of selected CPI items.
Energy is the monthly series from 1993, plus annual averages before 1993.
Index workbooks are not saved.
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

import openpyxl

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, log_status

FOOD_URL = "https://dam-api.bfs.admin.ch/hub/api/dam/assets/37071026/master"
FUEL_URL = "https://dam-api.bfs.admin.ch/hub/api/dam/assets/37071053/master"
TMP = Path(r"E:\grocery-tmp")


def price_str(value) -> str:
    if isinstance(value, bool) or value is None:
        return ""
    if isinstance(value, (int, float)):
        return f"{value:.4f}".rstrip("0").rstrip(".")
    return ""


def german(value) -> str:
    line = str(value or "").split("\n")[0].strip()
    if not line:
        return ""
    if " / " not in line:
        return re.split(r"\s{2,}", line)[0].strip()
    left, right = line.split(" / ", 1)
    extra = re.search(r"(\d.*)$", right)
    if extra and not re.search(r"\d", left):
        return f"{left.strip()} {extra.group(1).strip()}"
    return left.strip()


def qty_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, int):
        return str(value)
    return str(value).strip()


def download(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    response = session().get(url, timeout=90)
    response.raise_for_status()
    if response.content[:2] != b"PK":
        raise RuntimeError(f"not xlsx {url} {response.status_code}")
    dest.write_bytes(response.content)


def collect_food(path: Path) -> int:
    book = openpyxl.load_workbook(TMP / "ch_food.xlsx", read_only=True, data_only=True)
    sheet = book[book.sheetnames[0]]
    rows = sheet.iter_rows(values_only=True)
    header = [next(rows) for _ in range(4)]
    valid = header[3][0]
    valid_from = valid.strftime("%Y-%m-%d") if isinstance(valid, datetime) else "2026-11-01"
    out = GzipCsv(path, blank().keys())
    category = ""
    try:
        for row in rows:
            name = str(row[0] or "").strip()
            if not name or name.startswith("Artikel") or name.startswith("Articles"):
                continue
            price = price_str(row[3] if len(row) > 3 else None)
            if not price:
                if name:
                    category = name
                continue
            french = str(row[4] or "").strip() if len(row) > 4 else ""
            item = blank()
            item.update(
                {
                    "country": "CH",
                    "currency": "CHF",
                    "chain": "BFS",
                    "region": "Schweiz",
                    "product": name,
                    "category": category,
                    "unit": " ".join(x for x in (qty_text(row[1]), qty_text(row[2])) if x),
                    "regular_price": price,
                    "promo_text": french,
                    "valid_from": valid_from,
                    "price_kind": "weekly_observed",
                    "source": "bfs",
                    "source_url": FOOD_URL,
                }
            )
            out.write(item)
        out.close()
    except Exception:
        out.abort()
        raise
    finally:
        book.close()
    return out.rows


def collect_fuel(path: Path) -> int:
    book = openpyxl.load_workbook(TMP / "ch_fuel.xlsx", read_only=True, data_only=True)
    out = GzipCsv(path, blank().keys())
    try:
        for sheet_name, annual in (("Monat - Mois", False), ("Jahr - Année", True)):
            sheet = book[sheet_name]
            groups = []
            variants = []
            units = []
            current = ""
            for index, row in enumerate(sheet.iter_rows(values_only=True)):
                if index == 3:
                    for value in row:
                        if value not in (None, ""):
                            current = german(value)
                        groups.append(current)
                    continue
                if index == 4:
                    variants = [german(value) for value in row]
                    continue
                if index == 5:
                    units = [german(value) for value in row]
                    continue
                if index < 6:
                    continue
                stamp = row[0]
                if isinstance(stamp, datetime):
                    year = stamp.year
                    valid_from = stamp.strftime("%Y-%m-%d")
                    valid_to = ""
                    kind = "Monatswerte"
                elif isinstance(stamp, int) and 1900 <= stamp <= 2100:
                    year = stamp
                    valid_from = f"{stamp}-01-01"
                    valid_to = f"{stamp}-12-31"
                    kind = "Jahresdurchschnitt"
                else:
                    continue
                if annual and year >= 1993:
                    continue
                for col in range(1, len(row)):
                    price = price_str(row[col])
                    if not price:
                        continue
                    group = groups[col] if col < len(groups) else ""
                    variant = variants[col] if col < len(variants) else ""
                    product = f"{group}, {variant}" if group and variant else (variant or group)
                    item = blank()
                    item.update(
                        {
                            "country": "CH",
                            "currency": "CHF",
                            "chain": "BFS",
                            "region": "Schweiz",
                            "product": product,
                            "category": group,
                            "unit": units[col] if col < len(units) else "",
                            "regular_price": price,
                            "promo_text": kind,
                            "valid_from": valid_from,
                            "valid_to": valid_to,
                            "price_kind": "weekly_observed",
                            "source": "bfs",
                            "source_url": FUEL_URL,
                        }
                    )
                    out.write(item)
        out.close()
    except Exception:
        out.abort()
        raise
    finally:
        book.close()
    return out.rows


def main() -> None:
    food = DATA / "CH" / "average_prices.csv.gz"
    fuel = DATA / "CH" / "energy_prices.csv.gz"
    if done(food) and done(fuel):
        log_status("ch_skip", {})
        return
    download(FOOD_URL, TMP / "ch_food.xlsx")
    download(FUEL_URL, TMP / "ch_fuel.xlsx")
    food_rows = collect_food(food)
    fuel_rows = collect_fuel(fuel)
    mark(food)
    mark(fuel)
    log_status("ch_done", {"food_rows": food_rows, "fuel_rows": fuel_rows})


if __name__ == "__main__":
    main()
