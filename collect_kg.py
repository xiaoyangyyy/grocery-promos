"""Kyrgyzstan average consumer prices.

The detailed workbook is monthly, by item, from 2003.
The short annual workbooks add 1990-2002 in English.
"""

from __future__ import annotations

import io

import openpyxl
import xlrd

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

DETAIL_URL = "https://www.stat.gov.kg/en/statistics/download/operational/343/"
CITY_URL = "https://www.stat.gov.kg/en/statistics/download/operational/626/"
ANNUAL = (
    ("https://www.stat.gov.kg/en/statistics/download/dynamic/463/", "1 kg", "food"),
    ("https://www.stat.gov.kg/en/statistics/download/dynamic/464/", "1 piece", "non-food"),
)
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


def clean(value) -> str:
    return " ".join(str(value or "").replace("\xa0", " ").split())


def price_str(value) -> str:
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, (int, float)):
        return f"{float(value):.4f}".rstrip("0").rstrip(".")
    text = clean(value).replace(" ", "").replace(",", ".")
    if text in {"", "-", ".", "..", "…"}:
        return ""
    try:
        return f"{float(text):.4f}".rstrip("0").rstrip(".")
    except ValueError:
        return ""


def month_of(label: str) -> str:
    text = label.lower().replace("ё", "е")
    for stem, number in MONTHS:
        if text.startswith(stem):
            return number
    return ""


def write_item(out: GzipCsv, **fields) -> None:
    item = blank()
    item.update(
        {
            "country": "KG",
            "currency": "KGS",
            "chain": "National Statistical Committee",
            "region": "Kyrgyzstan",
            "price_kind": "weekly_observed",
            "source": "statkg",
        }
    )
    item.update(fields)
    out.write(item)


def sheet_region(title: str) -> str:
    name = title.split("_")[0].strip()
    if "Республика" in name:
        return ""
    return name


def write_detail(content: bytes, out: GzipCsv, url: str, region: str | None) -> int:
    book = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    written = 0
    try:
        for sheet in book.worksheets:
            this_region = region if region else sheet_region(sheet.title)
            if not this_region:
                continue
            loaded = list(sheet.iter_rows(values_only=True))
            header_at = None
            for index, row in enumerate(loaded[:8]):
                if any(len(clean(cell)) == 4 and clean(cell).isdigit() for cell in row):
                    header_at = index
                    break
            if header_at is None or header_at + 1 >= len(loaded):
                continue
            year = ""
            columns = []
            for col in range(max(len(loaded[header_at]), len(loaded[header_at + 1]))):
                year_cell = clean(loaded[header_at][col]) if col < len(loaded[header_at]) else ""
                if len(year_cell) == 4 and year_cell.isdigit():
                    year = year_cell
                period = clean(loaded[header_at + 1][col]) if col < len(loaded[header_at + 1]) else ""
                month = month_of(period)
                if year and month:
                    columns.append((col, f"{year}-{month}-01"))
            category = ""
            for row in loaded[header_at + 2 :]:
                code = clean(row[0] if row else "")
                product = clean(row[1] if len(row) > 1 else "")
                unit = clean(row[2] if len(row) > 2 else "")
                if not product:
                    continue
                priced = []
                for col, start in columns:
                    price = price_str(row[col] if col < len(row) else None)
                    if price:
                        priced.append((start, price))
                if not priced:
                    category = product
                    continue
                for start, price in priced:
                    write_item(
                        out,
                        barcode=code,
                        product=product,
                        category=category,
                        unit=unit,
                        region=this_region,
                        regular_price=price,
                        promo_text=sheet.title,
                        valid_from=start,
                        source_url=url,
                    )
                    written += 1
    finally:
        book.close()
    return written


def write_annual(content: bytes, unit: str, url: str, out: GzipCsv) -> int:
    book = xlrd.open_workbook(file_contents=content)
    sheet = book.sheet_by_index(0)
    years = {}
    for col in range(sheet.ncols):
        value = sheet.cell_value(4, col)
        if isinstance(value, float) and 1990 <= value <= 2002:
            years[col] = str(int(value))
    written = 0
    for row in range(6, sheet.nrows):
        product = clean(sheet.cell_value(row, 2))
        if not product:
            continue
        for col, year in years.items():
            price = price_str(sheet.cell_value(row, col))
            if not price:
                continue
            write_item(
                out,
                product=product,
                unit=unit,
                regular_price=price,
                promo_text="annual average",
                valid_from=f"{year}-01-01",
                source_url=url,
            )
            written += 1
    return written


def main() -> None:
    dest = DATA / "KG" / "retail_prices.csv.gz"
    cities = DATA / "KG" / "city_prices.csv.gz"
    http = session()
    if not done(dest):
        out = GzipCsv(dest, NORM_FIELDS)
        try:
            detail = http.get(DETAIL_URL, timeout=90)
            detail.raise_for_status()
            monthly = write_detail(detail.content, out, DETAIL_URL, "Kyrgyzstan")
            log_status("kg_monthly", {"rows": monthly})
            annual = 0
            for url, unit, kind in ANNUAL:
                response = http.get(url, timeout=40)
                response.raise_for_status()
                annual += write_annual(response.content, unit, url, out)
                log_status("kg_annual", {"kind": kind, "rows": annual})
            out.close()
        except Exception:
            out.abort()
            raise
        mark(dest)
        log_status("kg_done", {"monthly": monthly, "annual": annual})
    if done(cities):
        log_status("kg_city_skip", {})
        return
    out = GzipCsv(cities, NORM_FIELDS)
    try:
        response = http.get(CITY_URL, timeout=90)
        response.raise_for_status()
        rows = write_detail(response.content, out, CITY_URL, None)
        out.close()
    except Exception:
        out.abort()
        raise
    mark(cities)
    log_status("kg_cities", {"rows": rows})


if __name__ == "__main__":
    main()
