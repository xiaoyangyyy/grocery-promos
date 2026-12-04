"""Mongolia average prices of selected goods and services, by aimag and month.

National Statistics Office table DT_NSO_0600_019V1. Prices are in togrog.
"""

from __future__ import annotations

import csv
import io
import re
from urllib.parse import quote

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

TABLE = "Economy, environment/Consumer Price Index/DT_NSO_0600_019V1.px"
API = "https://data.1212.mn/api/v1/en/NSO/" + quote(TABLE, safe="/")
MONTH = re.compile(r"^\d{4}-\d{2}$")


def price_str(value: str) -> str:
    text = value.strip().replace(" ", "")
    if text in {"", "-", ".", "..", "…", "..."}:
        return ""
    text = text.replace(",", ".")
    try:
        return f"{float(text):.4f}".rstrip("0").rstrip(".")
    except ValueError:
        return ""


WEEKLY = (
    ("DT_NSO_0300_010V5.px", ""),
    ("DT_NSO_0600_001V4.px", "Ulaanbaatar"),
)
DATE = re.compile(r"^\d{4}-\d{2}(?:-\d{2})?$")


def table_url(name: str) -> str:
    path = "Economy, environment/Consumer Price Index/" + name
    return "https://data.1212.mn/api/v1/en/NSO/" + quote(path, safe="/")


def fetch_csv(http, url: str) -> str:
    meta = http.get(url, timeout=40)
    meta.raise_for_status()
    codes = [var["code"] for var in meta.json()["variables"]]
    body = {
        "query": [
            {"code": code, "selection": {"filter": "all", "values": ["*"]}}
            for code in codes
        ],
        "response": {"format": "csv"},
    }
    response = http.post(url, json=body, timeout=120)
    response.raise_for_status()
    return response.content.decode("utf-8-sig")


def write_weekly(text: str, out: GzipCsv, url: str, default_region: str) -> int:
    reader = csv.reader(io.StringIO(text))
    header = next(reader)
    region_at = None
    product_at = None
    dates = []
    for index, name in enumerate(header):
        low = name.lower()
        if "region" in low:
            region_at = index
        elif "product" in low or "goods" in low:
            product_at = index
        elif DATE.match(name):
            dates.append((index, name if len(name) == 10 else f"{name}-01"))
    if product_at is None or not dates:
        raise RuntimeError(f"unexpected weekly header {header[:6]}")
    written = 0
    for row in reader:
        product = " ".join(row[product_at].split()) if product_at < len(row) else ""
        if not product:
            continue
        if region_at is not None and region_at < len(row):
            region = " ".join(row[region_at].split())
        else:
            region = default_region
        for index, start in dates:
            if index >= len(row):
                continue
            price = price_str(row[index])
            if not price:
                continue
            item = blank()
            item.update(
                {
                    "country": "MN",
                    "currency": "MNT",
                    "chain": "National Statistics Office",
                    "region": region,
                    "product": product,
                    "regular_price": price,
                    "promo_text": "weekly",
                    "valid_from": start,
                    "price_kind": "weekly_observed",
                    "source": "nso1212",
                    "source_url": url,
                }
            )
            out.write(item)
            written += 1
    return written


def write_monthly(text: str, out: GzipCsv) -> tuple[int, int]:
    reader = csv.reader(io.StringIO(text))
    header = next(reader)
    months = [(index, name) for index, name in enumerate(header) if MONTH.match(name)]
    if not months:
        raise RuntimeError("no month columns")
    written = 0
    for row in reader:
        if len(row) < 2:
            continue
        region = " ".join(row[0].split())
        product = " ".join(row[1].split())
        if not region or not product:
            continue
        for index, month in months:
            if index >= len(row):
                continue
            price = price_str(row[index])
            if not price:
                continue
            item = blank()
            item.update(
                {
                    "country": "MN",
                    "currency": "MNT",
                    "chain": "National Statistics Office",
                    "region": region,
                    "product": product,
                    "regular_price": price,
                    "valid_from": f"{month}-01",
                    "price_kind": "weekly_observed",
                    "source": "nso1212",
                    "source_url": API,
                }
            )
            out.write(item)
            written += 1
    return written, len(months)


def main() -> None:
    dest = DATA / "MN" / "retail_prices.csv.gz"
    weekly = DATA / "MN" / "weekly_prices.csv.gz"
    http = session()
    if done(dest):
        log_status("mn_skip", {})
    else:
        out = GzipCsv(dest, NORM_FIELDS)
        try:
            written, months = write_monthly(fetch_csv(http, API), out)
            out.close()
        except Exception:
            out.abort()
            raise
        mark(dest)
        log_status("mn_done", {"rows": written, "months": months})
    if done(weekly):
        log_status("mn_weekly_skip", {})
        return
    out = GzipCsv(weekly, NORM_FIELDS)
    total = 0
    try:
        for name, region in WEEKLY:
            url = table_url(name)
            total += write_weekly(fetch_csv(http, url), out, url, region)
            log_status("mn_weekly_file", {"table": name, "rows": total})
        out.close()
    except Exception:
        out.abort()
        raise
    mark(weekly)
    log_status("mn_weekly_done", {"rows": total})


if __name__ == "__main__":
    main()
