"""Nigeria selected food prices, national average and zone.

Monthly workbooks are published by the National Bureau of Statistics.
"""

from __future__ import annotations

import io
import re
import time
import zipfile

import openpyxl

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

PAGE = "https://microdata.nigerianstat.gov.ng/index.php/catalog/162/related-materials"
MON = {
    "jan": "01",
    "feb": "02",
    "mar": "03",
    "apr": "04",
    "may": "05",
    "jun": "06",
    "jul": "07",
    "aug": "08",
    "sep": "09",
    "oct": "10",
    "nov": "11",
    "dec": "12",
}
SKIP = {"mom", "yoy", "highest", "lowest"}


def price_str(value) -> str:
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, (int, float)):
        return f"{float(value):.4f}".rstrip("0").rstrip(".")
    text = str(value).strip().replace(",", "")
    if text in {"", "-", ".", ".."}:
        return ""
    try:
        return f"{float(text):.4f}".rstrip("0").rstrip(".")
    except ValueError:
        return ""


def month_in(text: str) -> str:
    found = re.search(
        r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[\s_-]*(\d{2,4})",
        text.lower(),
    )
    if not found:
        return ""
    year = found.group(2)
    if len(year) == 2:
        year = "20" + year
    return f"{year}-{MON[found.group(1)]}-01"


def split_unit(name: str) -> tuple[str, str]:
    if "," not in name:
        return name, ""
    left, right = name.rsplit(",", 1)
    right = right.strip()
    if re.search(r"\d|\bkg\b|\bg\b|litre|liter|crate|loaf|tin|ml\b", right, re.I):
        return left.strip(), right
    return name, ""


def workbooks(content: bytes, filename: str) -> list[tuple[str, bytes]]:
    if content[:2] != b"PK":
        return []
    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile:
        return []
    names = archive.namelist()
    sheets = [name for name in names if name.lower().endswith((".xlsx", ".xlsm")) and not name.startswith("__MACOSX")]
    if sheets:
        return [(name, archive.read(name)) for name in sheets]
    if any(name.startswith("xl/") for name in names):
        return [(filename, content)]
    return []


def rows_from_xlsx(content: bytes, filename: str, url: str, best: dict) -> int:
    file_month = month_in(filename)
    book = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    written = 0
    try:
        for sheet in book.worksheets:
            loaded = list(sheet.iter_rows(values_only=True))
            header_at = None
            for index, row in enumerate(loaded[:12]):
                if "item" in str(row[0] or "").lower():
                    header_at = index
                    break
            if header_at is None:
                continue
            headers = [" ".join(str(cell or "").split()) for cell in loaded[header_at]]
            sheet_month = file_month or month_in(sheet.title)
            for row in loaded[header_at + 1 :]:
                raw = " ".join(str(row[0] or "").split()) if row else ""
                if not raw or raw.lower().startswith("item"):
                    continue
                product, unit = split_unit(raw)
                for col, header in enumerate(headers):
                    if col == 0 or col >= len(row) or not header:
                        continue
                    key = header.lower()
                    if key in SKIP or "change" in key or key.startswith("%"):
                        continue
                    price = price_str(row[col])
                    if not price:
                        continue
                    if key.startswith("average"):
                        start = month_in(header)
                        region = "Nigeria"
                        primary = bool(start) and start == sheet_month
                    else:
                        start = sheet_month
                        region = header
                        primary = True
                    if not start:
                        continue
                    item = blank()
                    item.update(
                        {
                            "country": "NG",
                            "currency": "NGN",
                            "chain": "National Bureau of Statistics",
                            "region": region,
                            "product": product,
                            "unit": unit,
                            "regular_price": price,
                            "promo_text": sheet.title,
                            "valid_from": start,
                            "price_kind": "weekly_observed",
                            "source": "nbs",
                            "source_url": url,
                        }
                    )
                    rank = 2 if primary else 1
                    slot = (product, region, start)
                    old = best.get(slot)
                    if old is None or rank >= old[0]:
                        best[slot] = (rank, item)
                        written += 1
    finally:
        book.close()
    return written


def main() -> None:
    dest = DATA / "NG" / "food_prices.csv.gz"
    if done(dest):
        log_status("ng_skip", {})
        return
    http = session()
    page = http.get(PAGE, timeout=40)
    page.raise_for_status()
    ids = sorted(set(re.findall(r"/catalog/162/download/(\d+)", page.text)), key=int)
    best: dict = {}
    for download_id in ids:
        url = f"https://microdata.nigerianstat.gov.ng/index.php/catalog/162/download/{download_id}"
        response = http.get(url, timeout=90)
        response.raise_for_status()
        books = workbooks(response.content, f"{download_id}.xlsx")
        added = 0
        for name, payload in books:
            added += rows_from_xlsx(payload, name, url, best)
        log_status("ng_file", {"id": download_id, "books": len(books), "kept": len(best), "added": added})
        time.sleep(0.3)
    if not best:
        raise RuntimeError("no Nigeria food prices")
    out = GzipCsv(dest, NORM_FIELDS)
    try:
        for _, item in best.values():
            out.write(item)
        out.close()
    except Exception:
        out.abort()
        raise
    mark(dest)
    log_status("ng_done", {"files": len(ids), "rows": len(best)})


if __name__ == "__main__":
    main()
