"""Singapore Department of Statistics average retail prices.

Monthly table M213761, plus annual years that sit outside the monthly span.
"""

from __future__ import annotations

import re

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

MONTHLY = "https://tablebuilder.singstat.gov.sg/api/table/tabledata/M213761"
ANNUAL = "https://tablebuilder.singstat.gov.sg/api/table/tabledata/M213821"
MONTHS = {
    "Jan": "01",
    "Feb": "02",
    "Mar": "03",
    "Apr": "04",
    "May": "05",
    "Jun": "06",
    "Jul": "07",
    "Aug": "08",
    "Sep": "09",
    "Oct": "10",
    "Nov": "11",
    "Dec": "12",
}


def price_str(value) -> str:
    if value is None or isinstance(value, bool):
        return ""
    text = str(value).strip()
    if text.lower() in {"", "-", "na", "n.a.", ".", "..", "null"}:
        return ""
    try:
        return f"{float(text):.4f}".rstrip("0").rstrip(".")
    except ValueError:
        return ""


def split_name(text: str) -> tuple[str, str]:
    matched = re.match(r"^(.*?)\s*\(([^)]+)\)\s*$", text)
    if not matched:
        return text, ""
    return matched.group(1).strip(), matched.group(2).strip()


def when(key: str) -> str:
    matched = re.fullmatch(r"(\d{4})\s+([A-Za-z]{3})", key.strip())
    if matched and matched.group(2) in MONTHS:
        return f"{matched.group(1)}-{MONTHS[matched.group(2)]}-01"
    if re.fullmatch(r"\d{4}", key.strip()):
        return f"{key.strip()}-01-01"
    return ""


def pages(http, url: str):
    offset = 0
    while True:
        response = http.get(url, params={"limit": 5000, "offset": offset}, timeout=90)
        response.raise_for_status()
        payload = response.json()["Data"]
        batch = payload.get("row") or []
        if not batch:
            break
        yield batch
        cells = sum(len(row.get("columns") or []) for row in batch)
        if cells < 5000:
            break
        offset += 5000


def write_rows(out: GzipCsv, records, table_id: str, url: str, skip_years: set[int], seen: set) -> int:
    rows = 0
    for record in records:
        product, unit = split_name(record.get("rowText") or "")
        series = str(record.get("seriesNo") or "")
        for column in record.get("columns") or []:
            key = str(column.get("key") or "").strip()
            start = when(key)
            if not start:
                continue
            if len(key) == 4 and int(start[:4]) in skip_years:
                continue
            marker = (table_id, series, start)
            if marker in seen:
                continue
            price = price_str(column.get("value"))
            if not price:
                continue
            seen.add(marker)
            item = blank()
            item.update(
                {
                    "country": "SG",
                    "currency": "SGD",
                    "chain": "Department of Statistics",
                    "region": "Singapore",
                    "barcode": series,
                    "product": product,
                    "unit": unit,
                    "regular_price": price,
                    "promo_text": table_id,
                    "valid_from": start,
                    "price_kind": "weekly_observed",
                    "source": "singstat",
                    "source_url": url,
                }
            )
            out.write(item)
            rows += 1
    return rows


def main() -> None:
    dest = DATA / "SG" / "retail_prices.csv.gz"
    marker = dest.with_name(dest.name + ".ok")
    if marker.exists():
        log_status("sg_skip", {})
        return
    if dest.exists():
        dest.unlink()
    http = session()
    seen = set()
    years = set()
    out = GzipCsv(dest, NORM_FIELDS)
    try:
        monthly_rows = 0
        for batch in pages(http, MONTHLY):
            for record in batch:
                for column in record.get("columns") or []:
                    key = str(column.get("key") or "").strip()
                    start = when(key)
                    if start and len(key) > 4:
                        years.add(int(start[:4]))
            monthly_rows += write_rows(out, batch, "M213761", MONTHLY, set(), seen)
        annual_rows = 0
        for batch in pages(http, ANNUAL):
            annual_rows += write_rows(out, batch, "M213821", ANNUAL, years, seen)
        out.close()
    except Exception:
        out.abort()
        raise
    mark(dest)
    log_status("sg_done", {"monthly_rows": monthly_rows, "annual_rows": annual_rows, "products": len({key[1] for key in seen})})


if __name__ == "__main__":
    main()
