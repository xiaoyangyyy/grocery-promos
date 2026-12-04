"""Queensland published pump prices, one file per month.

The open-data CSV link returns an empty 202. The datastore dump of the same
resource is the full table. Price is published in tenths of one cent per litre.
"""

from __future__ import annotations

import csv
import io
import re
import time

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

SEARCH = "https://www.data.qld.gov.au/api/3/action/package_search?q=fuel%20price%20reporting&rows=30"
MONTHS = {
    "january": 1,
    "february": 2,
    "febuary": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}


def key_name(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (value or "").lower())


def field(row: dict, *names: str) -> str:
    wanted = {key_name(name) for name in names}
    for key, value in row.items():
        if key_name(key) in wanted and value is not None:
            return str(value)
    return ""


def price_str(value: str) -> str:
    text = (value or "").strip().replace(",", "")
    if not text:
        return ""
    try:
        number = float(text)
    except ValueError:
        return ""
    if number <= 0:
        return ""
    if number >= 500:
        number /= 1000.0
    elif number >= 40:
        number /= 100.0
    return f"{number:.4f}".rstrip("0").rstrip(".")


def period_of(name: str) -> str:
    low = name.lower()
    year = re.search(r"(20\d{2})", name)
    month = next((number for word, number in MONTHS.items() if word in low), 0)
    if not year or not month:
        return ""
    return f"{year.group(1)}-{month:02d}"


def resources(http) -> list[tuple[str, str, str]]:
    response = http.get(SEARCH, timeout=60)
    response.raise_for_status()
    found = []
    for package in response.json()["result"]["results"]:
        title = (package.get("title") or "").lower()
        if "fuel price reporting" not in title:
            continue
        for resource in package.get("resources") or []:
            if (resource.get("format") or "").upper() != "CSV":
                continue
            name = resource.get("name") or ""
            if "fuel price" not in name.lower():
                continue
            period = period_of(name)
            if not period:
                continue
            found.append((period, resource["id"], resource.get("url") or ""))
    return sorted(set(found))


def main() -> None:
    http = session()
    items = resources(http)
    log_status("au_qld_files", {"files": len(items)})
    for period, resource_id, source_url in items:
        dest = DATA / "AU" / f"qld_fuel_{period}.csv.gz"
        if done(dest):
            continue
        dump = f"https://www.data.qld.gov.au/datastore/dump/{resource_id}"
        response = http.get(dump, timeout=180)
        if response.status_code != 200 or not response.content.startswith(b"_id,"):
            log_status("au_qld_skip", {"period": period, "status": response.status_code})
            continue
        reader = csv.DictReader(io.StringIO(response.content.decode("utf-8", "replace")))
        out = GzipCsv(dest, NORM_FIELDS)
        try:
            for row in reader:
                amount = price_str(field(row, "Price"))
                product = field(row, "Fuel_Type", "Fuel Type").strip()
                stamp = field(row, "TransactionDateutc").strip()
                if not amount or not product or len(stamp) < 10:
                    continue
                item = blank()
                suburb = field(row, "Site_Suburb", "Site Suburb").strip()
                item.update(
                    {
                        "country": "AU",
                        "currency": "AUD",
                        "chain": field(row, "Site_Brand", "Site Brand").strip() or "Queensland fuel",
                        "store_id": field(row, "SiteId").strip(),
                        "store_name": field(row, "Site_Name", "Site Name").strip(),
                        "region": f"{suburb}, QLD".strip(", "),
                        "product": product,
                        "unit": "1 litre",
                        "regular_price": amount,
                        "valid_from": stamp[:10],
                        "price_kind": "shelf",
                        "source": "qld",
                        "source_url": source_url or dump,
                    }
                )
                out.write(item)
            if out.rows == 0:
                out.abort()
                log_status("au_qld_empty", {"period": period})
                continue
            out.close()
            mark(dest)
            log_status("au_qld_done", {"period": period, "rows": out.rows})
        except Exception as exc:
            out.abort()
            log_status("au_qld_fail", {"period": period, "error": type(exc).__name__})
            continue
        time.sleep(0.4)


if __name__ == "__main__":
    main()
