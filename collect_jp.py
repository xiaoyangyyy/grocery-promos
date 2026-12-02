"""Japan retail price survey: city x item x month, food items only.

Official e-Stat workbooks. Annual files already contain the twelve months.
"""

from __future__ import annotations

import os
import re
import time

import openpyxl
import requests

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

YEARS = list(range(2015, 2026))
TMP = r"E:\grocery-tmp\jp.xlsx"
FOOD_MIN = 1000
FOOD_MAX = 2999


def _ids(html: str) -> list[str]:
    return sorted(set(re.findall(r"statInfId=(\d+)", html)))


def _text(cell) -> str:
    if cell is None:
        return ""
    if isinstance(cell, float) and cell.is_integer():
        return str(int(cell))
    return str(cell).strip()


def _price(cell) -> str:
    text = _text(cell).replace(",", "")
    if not text or text in {"-", "…", "...", "－", "―", "x", "X"}:
        return ""
    try:
        float(text)
    except ValueError:
        return ""
    return text


def _meta(rows: list[tuple]) -> dict:
    labels = {"銘柄符号：": "code", "品目：": "product", "銘柄：": "brand", "単位：": "unit"}
    found = {}
    for row in rows[:20]:
        cells = list(row)
        for i, cell in enumerate(cells[:-1]):
            label = _text(cell)
            if label in labels:
                found[labels[label]] = _text(cells[i + 1])
    return found


def _layout(rows: list[tuple]) -> tuple[int, int, list[tuple[int, str]]]:
    header = next((i for i, row in enumerate(rows) if any(_text(cell) == "地域コード" for cell in row)), -1)
    if header < 0 or header + 1 >= len(rows):
        return -1, -1, []
    labels = [_text(cell) for cell in rows[header]]
    city_col = labels.index("地域") if "地域" in labels else -1
    codes = [_text(cell) for cell in rows[header - 1]] if header else []
    months = []
    for index, code in enumerate(codes):
        if len(code) >= 6 and code[:4].isdigit() and code[-2:].isdigit():
            month = code[-2:]
            if month != "00" and 1 <= int(month) <= 12 and not code.endswith("0000"):
                months.append((index, month))
    return header, city_col, months


def _sheets(path: str):
    if open(path, "rb").read(2) == b"PK":
        book = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            for name in book.sheetnames:
                yield list(book[name].iter_rows(values_only=True))
        finally:
            book.close()
        return
    import xlrd

    book = xlrd.open_workbook(path)
    for index in range(book.nsheets):
        sheet = book.sheet_by_index(index)
        yield [tuple(sheet.row_values(i)) for i in range(sheet.nrows)]


def _after(texts: list[str], label: str) -> str:
    if label not in texts:
        return ""
    skip = {"銘柄", "単位", "Item", "Specification", "Unit", "単位：", "銘柄："}
    for value in texts[texts.index(label) + 1 :]:
        if value and value not in skip:
            return value
    return ""


def _write_book(path: str, writer: GzipCsv, source_url: str) -> int:
    """Both layouts put the item code in column 2 and Jan-Dec prices in columns 11-22."""
    written = 0
    for rows in _sheets(path):
        product = brand = unit = ""
        for row in rows:
            texts = [_text(cell) for cell in row]
            if "品目：" in texts or "品目" in texts:
                product = _after(texts, "品目：") or _after(texts, "品目")
                brand = _after(texts, "銘柄：") or _after(texts, "銘柄")
                unit = _after(texts, "単位：") or _after(texts, "単位")
                continue
            if "銘柄：" in texts or "銘柄" in texts:
                brand = _after(texts, "銘柄：") or _after(texts, "銘柄")
                continue
            if "単位：" in texts or "単位" in texts:
                unit = _after(texts, "単位：") or _after(texts, "単位")
                continue
            code = texts[2] if len(texts) > 2 else ""
            city = texts[8] if len(texts) > 8 else ""
            if not (code.isdigit() and len(code) == 4 and city):
                continue
            if not (FOOD_MIN <= int(code) <= FOOD_MAX):
                continue
            year = texts[1] if len(texts) > 1 else ""
            if not year.isdigit():
                year = ""
            for offset, col in enumerate(range(11, 23)):
                if col >= len(row):
                    continue
                price = _price(row[col])
                if not price:
                    continue
                out = blank()
                out.update(
                    {
                        "country": "JP",
                        "currency": "JPY",
                        "chain": "小売物価統計調査",
                        "region": city,
                        "barcode": code,
                        "product": product,
                        "brand": brand,
                        "unit": unit,
                        "regular_price": price,
                        "valid_from": f"{year}-{offset + 1:02d}" if year else f"{offset + 1:02d}",
                        "price_kind": "weekly_observed",
                        "source": "estat",
                        "source_url": source_url,
                    }
                )
                writer.write(out)
                written += 1
    return written


def collect_jp(s: requests.Session) -> None:
    for year in YEARS:
        dest = DATA / "JP" / f"retail_{year}.csv.gz"
        if done(dest):
            log_status("jp_skip", {"year": year})
            continue
        page = (
            "https://www.e-stat.go.jp/stat-search/files?cycle=7&layout=datalist"
            f"&page=1&toukei=00200571&tstat=000000680001&year={year}0"
        )
        html = ""
        error = ""
        for attempt in range(5):
            try:
                resp = s.get(page, timeout=40)
                if resp.status_code == 200 and "statInfId=" in resp.text:
                    html = resp.text
                    break
                error = f"status {resp.status_code}"
            except Exception as exc:
                error = str(exc)[:160]
            time.sleep(8 + attempt * 4)
        if not html:
            log_status("jp_year_fail", {"year": year, "error": error})
            continue
        ids = _ids(html)
        log_status("jp_year", {"year": year, "files": len(ids)})
        if not ids:
            continue
        os.makedirs(os.path.dirname(TMP), exist_ok=True)
        writer = GzipCsv(dest, NORM_FIELDS)
        failed = False
        try:
            for stat_id in ids:
                url = f"https://www.e-stat.go.jp/stat-search/file-download?statInfId={stat_id}&fileKind=0"
                raw = b""
                for attempt in range(4):
                    try:
                        resp = s.get(url, timeout=90)
                        body = resp.content
                        if resp.status_code == 200 and (body[:2] == b"PK" or body[:4] == b"\xd0\xcf\x11\xe0"):
                            raw = body
                            break
                    except Exception:
                        time.sleep(6 + attempt * 4)
                if not raw:
                    failed = True
                    log_status("jp_file_fail", {"year": year, "id": stat_id})
                    continue
                open(TMP, "wb").write(raw)
                added = _write_book(TMP, writer, url)
                log_status("jp_file", {"year": year, "id": stat_id, "rows": added, "total": writer.rows})
                time.sleep(0.8)
        except Exception:
            writer.abort()
            raise
        writer.close()
        if not failed:
            mark(dest)
        log_status("jp_year_done", {"year": year, "rows": writer.rows, "complete": not failed})


def main() -> None:
    collect_jp(session())


if __name__ == "__main__":
    main()
