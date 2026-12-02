"""Panama ACODECO supermarket prices, one row per store and product."""

from __future__ import annotations

import csv
import io
import re

import requests

from collect_open import blank, done, load_bytes, mark, num, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

PAGES = [
    "https://data.amerigeoss.org/dataset/acodeco-precios-de-productos-de-cba-2022",
    "https://data.amerigeoss.org/dataset/acodeco-precios-de-productos-de-cba-2021",
    "https://data.amerigeoss.org/dataset/acodeco-precios-de-productos-de-cba-febrero-2020",
    "https://data.amerigeoss.org/dataset/precios-de-productos-de-cba-marzo-y-abril-2019",
]

MONTHS = {
    "ene": "01",
    "feb": "02",
    "mar": "03",
    "abr": "04",
    "may": "05",
    "jun": "06",
    "jul": "07",
    "ago": "08",
    "sep": "09",
    "sept": "09",
    "oct": "10",
    "nov": "11",
    "dic": "12",
}


def _csv_urls(html: str) -> list[str]:
    found = re.findall(r"https://www\.datosabiertos\.gob\.pa/[^\"']+\.csv", html, flags=re.I)
    return sorted(set(found))


def _when(url: str) -> str:
    name = url.rsplit("/", 1)[-1].lower()
    match = re.search(r"(ene|feb|mar|abr|may|jun|jul|ago|sept|sep|oct|nov|dic)[a-z]*[^0-9]*((?:19|20)\d{2})", name)
    if not match:
        return ""
    return f"{match.group(2)}-{MONTHS[match.group(1)]}"


def _decode(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace")


def _rows(text: str) -> list[dict]:
    sample = text[:2000]
    delimiter = ";" if sample.count(";") > sample.count(",") else ","
    lines = text.splitlines()
    start = 0
    for i, line in enumerate(lines[:8]):
        if line.lower().startswith("producto"):
            start = i
            break
    return list(csv.DictReader(io.StringIO("\n".join(lines[start:])), delimiter=delimiter))


def collect_pa(s: requests.Session) -> None:
    dest = DATA / "PA" / "supermarket_prices.csv.gz"
    if done(dest):
        log_status("pa_skip", {"path": str(dest)})
        return
    urls = []
    for page in PAGES:
        try:
            html = s.get(page, timeout=40).text
        except Exception as exc:
            log_status("pa_page_skip", {"page": page, "error": str(exc)[:160]})
            continue
        found = _csv_urls(html)
        log_status("pa_page", {"page": page.rsplit("/", 1)[-1], "csv": len(found)})
        urls.extend(found)
    urls = sorted(set(urls))
    if not urls:
        raise RuntimeError("no Panama csv files")
    writer = GzipCsv(dest, NORM_FIELDS)
    try:
        for url in urls:
            raw = load_bytes(s, url)
            table = _rows(_decode(raw))
            if not table:
                log_status("pa_file_skip", {"file": url.rsplit("/", 1)[-1], "error": "empty"})
                continue
            product_key = next((key for key in table[0] if key and key.lower().startswith("producto")), "")
            unit_key = next((key for key in table[0] if key and key.lower().startswith("medida")), "")
            stores = [key for key in table[0] if key and key not in {product_key, unit_key}]
            when = _when(url)
            for row in table:
                product = (row.get(product_key) or "").strip()
                if not product:
                    continue
                controlled = "*" in product
                for store in stores:
                    price = num((row.get(store) or "").strip())
                    if not price:
                        continue
                    out = blank()
                    out.update(
                        {
                            "country": "PA",
                            "currency": "PAB",
                            "chain": store.strip(),
                            "store_name": store.strip(),
                            "region": "Ciudad de Panama",
                            "product": product.replace("*", "").strip(),
                            "unit": (row.get(unit_key) or "").strip(),
                            "regular_price": price,
                            "promo_text": "precio controlado" if controlled else "",
                            "valid_from": when,
                            "price_kind": "shelf",
                            "source": "acodeco",
                            "source_url": url,
                        }
                    )
                    writer.write(out)
            log_status("pa_file", {"file": url.rsplit("/", 1)[-1], "rows": writer.rows})
    except Exception:
        writer.abort()
        raise
    writer.close()
    mark(dest)
    log_status("pa_done", {"files": len(urls), "rows": writer.rows, "path": str(dest)})


def main() -> None:
    collect_pa(session())


if __name__ == "__main__":
    main()
