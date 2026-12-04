"""Uzbekistan average prices of selected goods, in soum per kilogram.

National store and market series, plus market prices by region.
The combined store-and-market file is left out so those prices are not stored twice.
"""

from __future__ import annotations

import csv
import io
import re

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

FILES = (
    ("1329", "Uzbekistan", "stores"),
    ("1327", "Uzbekistan", "markets"),
    ("3771", "Andijan", "markets"),
    ("3772", "Bukhara", "markets"),
    ("3773", "Jizzakh", "markets"),
    ("3774", "Kashkadarya", "markets"),
    ("3775", "Navoi", "markets"),
    ("3776", "Namangan", "markets"),
    ("3777", "Samarkand", "markets"),
    ("3778", "Surkhandarya", "markets"),
    ("3779", "Sirdarya", "markets"),
    ("3780", "Tashkent city", "markets"),
    ("3781", "Tashkent region", "markets"),
    ("3782", "Fergana", "markets"),
    ("3783", "Khorezm", "markets"),
    ("3784", "Karakalpakstan", "markets"),
)
MONTH = re.compile(r"^(\d{4})-[MМmм](\d{2})$")


def price_str(value: str) -> str:
    text = value.strip().replace(" ", "").replace(",", ".")
    if text in {"", "-", ".", ".."}:
        return ""
    try:
        number = float(text)
    except ValueError:
        return ""
    if number <= 0:
        return ""
    return f"{number:.4f}".rstrip("0").rstrip(".")


def write_file(content: bytes, region: str, channel: str, url: str, out: GzipCsv) -> int:
    reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
    months = []
    for name in reader.fieldnames or []:
        found = MONTH.match(name.strip())
        if found:
            months.append((name, f"{found.group(1)}-{found.group(2)}-01"))
    written = 0
    for row in reader:
        product = (row.get("Klassifikator_en") or row.get("Klassifikator_ru") or "").strip()
        if not product:
            continue
        code = (row.get("Code") or "").strip()
        for column, start in months:
            price = price_str(row.get(column) or "")
            if not price:
                continue
            item = blank()
            item.update(
                {
                    "country": "UZ",
                    "currency": "UZS",
                    "chain": "Statistics Agency",
                    "region": region,
                    "barcode": code,
                    "product": product,
                    "unit": "1 kg",
                    "regular_price": price,
                    "promo_text": channel,
                    "valid_from": start,
                    "price_kind": "weekly_observed",
                    "source": "statuz",
                    "source_url": url,
                }
            )
            out.write(item)
            written += 1
    return written


def main() -> None:
    dest = DATA / "UZ" / "retail_prices.csv.gz"
    if done(dest):
        log_status("uz_skip", {})
        return
    http = session()
    out = GzipCsv(dest, NORM_FIELDS)
    total = 0
    try:
        for file_id, region, channel in FILES:
            url = f"https://api.siat.stat.uz/media/uploads/sdmx/sdmx_data_{file_id}.csv"
            response = http.get(url, timeout=40)
            response.raise_for_status()
            added = write_file(response.content, region, channel, url, out)
            total += added
            log_status("uz_file", {"id": file_id, "region": region, "rows": added})
        out.close()
    except Exception:
        out.abort()
        raise
    mark(dest)
    log_status("uz_done", {"files": len(FILES), "rows": total})


if __name__ == "__main__":
    main()
