"""Kazakhstan retail prices of selected goods and services, by city.

Each monthly workbook is published by the Bureau of National Statistics.
"""

from __future__ import annotations

import io
import re
import time
from urllib.parse import urljoin

import openpyxl

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

PAGE = "https://stat.gov.kz/ru/industries/economy/prices/spreadsheets/?name=19087&period=&type=&year="
MONTHS = (
    ("январ", "01"),
    ("феврал", "02"),
    ("март", "03"),
    ("апрел", "04"),
    ("май", "05"),
    ("июн", "06"),
    ("июл", "07"),
    ("август", "08"),
    ("сентябр", "09"),
    ("октябр", "10"),
    ("ноябр", "11"),
    ("декабр", "12"),
)


def price_str(value) -> str:
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, (int, float)):
        return f"{float(value):.4f}".rstrip("0").rstrip(".")
    text = str(value).strip().replace(" ", "").replace(",", ".")
    if text in {"", "-", ".", ".."}:
        return ""
    try:
        return f"{float(text):.4f}".rstrip("0").rstrip(".")
    except ValueError:
        return ""


def valid_from(title: str) -> str:
    text = title.lower().replace("ё", "е")
    year = re.search(r"(20\d{2})", title)
    if not year:
        return ""
    for stem, number in MONTHS:
        if stem in text:
            return f"{year.group(1)}-{number}-01"
    return ""


def links(http) -> list[tuple[str, str]]:
    found = {}
    for year in ["", *map(str, range(2018, 2027))]:
        response = http.get(PAGE + year, timeout=40)
        response.raise_for_status()
        for href, title in re.findall(
            r'href="(/api/iblock/element/\d+/file/ru/)"[^>]*>\s*([^<]{8,180})',
            response.text,
        ):
            title = " ".join(title.split())
            if "розничные цены" not in title.lower():
                continue
            found.setdefault(href, title)
        time.sleep(0.3)
    return sorted(found.items())


def rows_from_book(content: bytes, start: str, url: str, out: GzipCsv) -> int:
    book = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    written = 0
    try:
        for sheet in book.worksheets:
            loaded = list(sheet.iter_rows(values_only=True))
            header_at = None
            for index, row in enumerate(loaded):
                cells = [" ".join(str(cell or "").split()) for cell in row]
                filled = [cell for cell in cells if cell]
                if len(filled) >= 4 and ("Республика Казахстан" in cells or ("Астана" in cells and "Алматы" in cells)):
                    header_at = index
                    break
            if header_at is None:
                continue
            headers = [" ".join(str(cell or "").split()) for cell in loaded[header_at]]
            category = " ".join(str(loaded[0][0] or "").split()) if loaded and loaded[0] else sheet.title
            for row in loaded[header_at + 1 :]:
                product = " ".join(str(row[0] or "").split()) if row else ""
                if not product or product.lower().startswith("в те"):
                    continue
                for col, region in enumerate(headers):
                    if col == 0 or not region or col >= len(row):
                        continue
                    price = price_str(row[col])
                    if not price:
                        continue
                    item = blank()
                    item.update(
                        {
                            "country": "KZ",
                            "currency": "KZT",
                            "chain": "Bureau of National Statistics",
                            "region": region,
                            "product": product,
                            "category": category,
                            "regular_price": price,
                            "promo_text": sheet.title,
                            "valid_from": start,
                            "price_kind": "weekly_observed",
                            "source": "statgovkz",
                            "source_url": url,
                        }
                    )
                    out.write(item)
                    written += 1
    finally:
        book.close()
    return written


def main() -> None:
    dest = DATA / "KZ" / "retail_prices.csv.gz"
    if done(dest):
        log_status("kz_skip", {})
        return
    http = session()
    files = links(http)
    if not files:
        raise RuntimeError("no Kazakhstan price files")
    out = GzipCsv(dest, NORM_FIELDS)
    total = 0
    try:
        for href, title in files:
            start = valid_from(title)
            if not start:
                log_status("kz_skip_file", {"title": title[:120]})
                continue
            url = urljoin("https://stat.gov.kz", href)
            response = http.get(url, timeout=60)
            response.raise_for_status()
            if response.content[:2] != b"PK":
                log_status("kz_skip_file", {"title": title[:80], "error": "not xlsx"})
                continue
            total += rows_from_book(response.content, start, url, out)
            log_status("kz_file", {"month": start, "rows": total})
            time.sleep(0.4)
        out.close()
    except Exception:
        out.abort()
        raise
    mark(dest)
    log_status("kz_done", {"files": len(files), "rows": total})


if __name__ == "__main__":
    main()
