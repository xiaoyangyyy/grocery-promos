"""Palestine average consumer prices of selected goods.

PCBS annual price bulletins include one sheet of item prices in Israeli
shekels by region. The other sheets in those workbooks are price indexes
and are not saved.
"""

from __future__ import annotations

import io
import re
import zipfile

import openpyxl

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

PAGE = "https://www.pcbs.gov.ps/site/lang__en/695/default.aspx"
FALLBACK = [
    (2023, "2699"),
    (2022, "2663"),
    (2021, "2608"),
    (2020, "2563"),
    (2019, "2521"),
]


def clean(value) -> str:
    return " ".join(str(value or "").replace("*", " ").split())


def price_str(value) -> str:
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, (int, float)):
        if float(value) <= 0:
            return ""
        return f"{float(value):.4f}".rstrip("0").rstrip(".")
    text = clean(value).replace(",", "")
    if text in {"", "-", ".", "..", "…", "x"}:
        return ""
    try:
        number = float(text)
    except ValueError:
        return ""
    if number <= 0:
        return ""
    return f"{number:.4f}".rstrip("0").rstrip(".")


def bulletins(html: str) -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []
    pattern = re.compile(
        r"Annual Bulletin[\s\S]{0,80}?(20\d\d)[\s\S]{0,600}?/downloads/zip/(\d+)-x\.zip",
        re.I,
    )
    seen = set()
    for match in pattern.finditer(html):
        year, zid = int(match.group(1)), match.group(2)
        if year in seen:
            continue
        seen.add(year)
        found.append((year, zid))
    return found or FALLBACK


def is_price_sheet(rows: list[tuple]) -> bool:
    title = " ".join(str(cell or "") for row in rows[:3] for cell in row)
    return "لسلع مختارة" in title or "selected commodit" in title.lower()


ENGLISH = ("west bank", "gaza", "jerusalem", "palestine")
ARABIC = ("الضفة", "غزة", "القدس", "فلسطين")


def region_hits(row: tuple) -> list[tuple[int, str]]:
    hits = []
    for col, cell in enumerate(row):
        text = clean(cell)
        if col < 4 or not text:
            continue
        low = text.lower()
        if any(key in low for key in ENGLISH) or any(key in text for key in ARABIC):
            hits.append((col, text))
    return hits


def region_columns(rows: list[tuple]) -> tuple[int, list[tuple[int, str]]]:
    for index, row in enumerate(rows[:15]):
        hits = region_hits(row)
        if len(hits) < 2:
            continue
        if index + 1 < len(rows):
            english = {col: text for col, text in region_hits(rows[index + 1])}
            if len(english) >= 2:
                hits = [(col, english.get(col, text)) for col, text in hits]
        return index, hits
    return -1, []


def parse_sheet(rows: list[tuple], year: int, url: str, out: GzipCsv) -> int:
    header_i, regions = region_columns(rows)
    if header_i < 0:
        return 0
    category = ""
    written = 0
    for row in rows[header_i + 1 :]:
        cells = list(row)
        code = clean(cells[0] if cells else "")
        product = clean(cells[1] if len(cells) > 1 else "")
        if re.fullmatch(r"\d{5,}", code) is None:
            if product and not any(price_str(cells[col]) for col, _ in regions if col < len(cells)):
                category = product
            continue
        brand = clean(cells[2] if len(cells) > 2 else "")
        origin = clean(cells[3] if len(cells) > 3 else "")
        unit = clean(cells[4] if len(cells) > 4 else "")
        if origin:
            brand = f"{brand} / {origin}" if brand else origin
        for col, region in regions:
            if col >= len(cells):
                continue
            price = price_str(cells[col])
            if not price:
                continue
            item = blank()
            item.update(
                {
                    "country": "PS",
                    "currency": "ILS",
                    "chain": "PCBS",
                    "region": region,
                    "barcode": code,
                    "product": product,
                    "brand": brand,
                    "category": category,
                    "unit": unit,
                    "regular_price": price,
                    "valid_from": f"{year}-01-01",
                    "valid_to": f"{year}-12-31",
                    "price_kind": "weekly_observed",
                    "source": "pcbs",
                    "source_url": url,
                }
            )
            out.write(item)
            written += 1
    return written


def main() -> None:
    dest = DATA / "PS" / "average_prices.csv.gz"
    if done(dest):
        log_status("ps_skip", {"path": str(dest)})
        return
    http = session()
    page = http.get(PAGE, timeout=40)
    page.raise_for_status()
    years = bulletins(page.text)
    log_status("ps_bulletins", {"years": [y for y, _ in years], "ids": [z for _, z in years]})
    out = GzipCsv(dest, NORM_FIELDS)
    try:
        total = 0
        for year, zid in years:
            url = f"https://www.pcbs.gov.ps/downloads/zip/{zid}-x.zip"
            response = http.get(url, timeout=60)
            response.raise_for_status()
            book = zipfile.ZipFile(io.BytesIO(response.content))
            name = next(n for n in book.namelist() if n.lower().endswith("xlsx"))
            wb = openpyxl.load_workbook(io.BytesIO(book.read(name)), read_only=True, data_only=True)
            year_rows = 0
            for sheet_name in wb.sheetnames:
                rows = list(wb[sheet_name].iter_rows(values_only=True))
                if not is_price_sheet(rows):
                    continue
                year_rows += parse_sheet(rows, year, url, out)
            wb.close()
            total += year_rows
            log_status("ps_year", {"year": year, "rows": year_rows})
        out.close()
        mark(dest)
        log_status("ps_done", {"rows": total, "years": len(years)})
    except Exception:
        out.abort()
        raise


if __name__ == "__main__":
    main()
