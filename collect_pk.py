"""Pakistan Bureau of Statistics essential-item prices.

Weekly annex: city minimum, average, and maximum for one week.
Monthly annex: city averages for the named month.
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

import openpyxl

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

WEEKLY_URL = "https://www.pbs.gov.pk/wp-content/uploads/2020/07/Annex_26.11.2026.xlsx"
MONTHLY_URL = "https://www.pbs.gov.pk/wp-content/uploads/2020/07/13.-SPI-Monthly-Prices-Annex-2.xlsx"
TMP = Path(r"E:\grocery-tmp")
MONTHS = {
    "january": "01",
    "february": "02",
    "march": "03",
    "april": "04",
    "may": "05",
    "june": "06",
    "july": "07",
    "august": "08",
    "september": "09",
    "october": "10",
    "november": "11",
    "december": "12",
}


def price_str(value) -> str:
    if value is None or isinstance(value, bool):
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


def download(url: str, dest: Path) -> None:
    response = session().get(url, timeout=90)
    response.raise_for_status()
    if response.content[:2] != b"PK":
        raise RuntimeError(f"not xlsx {url}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(response.content)


def city_name(value) -> str:
    text = str(value or "")
    text = text.split("(")[0]
    text = text.replace("\n", "").replace("-", "")
    text = " ".join(text.split())
    if not text or text.upper().startswith("SL") or "%" in text or "change" in text.lower():
        return ""
    if text.lower().startswith("average"):
        return "Pakistan"
    return text


def month_from_title(title: str) -> str:
    matched = re.search(r"(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{4})", title, flags=re.I)
    if not matched:
        return ""
    return f"{matched.group(2)}-{MONTHS[matched.group(1).lower()]}-01"


def collect_weekly(path: Path, out: GzipCsv) -> int:
    book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    sheet = book["Appendix-A"]
    cities: list[str] = []
    kinds: list[str] = []
    rows = 0
    try:
        for index, row in enumerate(sheet.iter_rows(values_only=True)):
            if index == 2:
                current = ""
                for cell in row:
                    text = str(cell or "").strip()
                    if text.upper().startswith("SL"):
                        current = ""
                    elif text:
                        current = city_name(text)
                    cities.append(current)
                continue
            if index == 3:
                kinds = [str(cell or "").strip().upper() for cell in row]
                continue
            if index < 6:
                continue
            product = str(row[1] or "").strip()
            unit = str(row[2] or "").strip() if len(row) > 2 else ""
            if not product or product.upper() in {"DESCRIPTION", "2"}:
                continue
            grouped: dict[str, dict[str, str]] = {}
            for col, kind in enumerate(kinds):
                if kind not in {"MIN", "AVG", "MAX"} or col >= len(cities) or col >= len(row):
                    continue
                city = cities[col]
                price = price_str(row[col])
                if not city or not price:
                    continue
                grouped.setdefault(city, {})[kind] = price
            for city, prices in grouped.items():
                if "AVG" not in prices:
                    continue
                item = blank()
                item.update(
                    {
                        "country": "PK",
                        "currency": "PKR",
                        "chain": "PBS",
                        "region": city,
                        "product": product,
                        "unit": unit,
                        "regular_price": prices["AVG"],
                        "price_min": prices.get("MIN", ""),
                        "price_max": prices.get("MAX", ""),
                        "promo_text": "weekly",
                        "valid_from": "2026-11-26",
                        "price_kind": "weekly_observed",
                        "source": "pbs",
                        "source_url": WEEKLY_URL,
                    }
                )
                out.write(item)
                rows += 1
    finally:
        book.close()
    return rows


def collect_monthly(path: Path, out: GzipCsv) -> int:
    book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    rows = 0
    try:
        for sheet in book.worksheets:
            loaded = list(sheet.iter_rows(values_only=True))
            if not loaded:
                continue
            title = str(loaded[0][0] or "")
            start = month_from_title(title)
            if not start or len(loaded) < 3:
                continue
            headers = [city_name(cell) for cell in loaded[1]]
            for row in loaded[2:]:
                product = str(row[1] or "").strip() if len(row) > 1 else ""
                unit = str(row[2] or "").strip() if len(row) > 2 else ""
                if not product or not product[0].isdigit() and product.lower().startswith("s."):
                    continue
                if product.lower().startswith("s. no"):
                    continue
                for col, city in enumerate(headers):
                    if not city or col >= len(row) or col < 3:
                        continue
                    price = price_str(row[col])
                    if not price:
                        continue
                    item = blank()
                    item.update(
                        {
                            "country": "PK",
                            "currency": "PKR",
                            "chain": "PBS",
                            "region": city,
                            "product": product,
                            "unit": unit,
                            "regular_price": price,
                            "promo_text": "monthly",
                            "valid_from": start,
                            "price_kind": "weekly_observed",
                            "source": "pbs",
                            "source_url": MONTHLY_URL,
                        }
                    )
                    out.write(item)
                    rows += 1
    finally:
        book.close()
    return rows


def main() -> None:
    dest = DATA / "PK" / "essential_prices.csv.gz"
    if done(dest):
        log_status("pk_skip", {})
        return
    download(WEEKLY_URL, TMP / "pk_annex.xlsx")
    download(MONTHLY_URL, TMP / "pk_monthly.xlsx")
    out = GzipCsv(dest, NORM_FIELDS)
    try:
        weekly = collect_weekly(TMP / "pk_annex.xlsx", out)
        monthly = collect_monthly(TMP / "pk_monthly.xlsx", out)
        out.close()
    except Exception:
        out.abort()
        raise
    mark(dest)
    log_status("pk_done", {"weekly_rows": weekly, "monthly_rows": monthly})


if __name__ == "__main__":
    main()
