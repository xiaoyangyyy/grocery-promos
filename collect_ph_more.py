"""Philippine Statistics Authority food prices, beyond the 2012 cereal file.

Retail prices for 1990-2021 and the current 2018-based series through 2026,
plus wholesale selling prices. Annual columns repeat the monthly average and
are skipped. Farm-gate prices and price indexes are not collected.
"""

from __future__ import annotations

import csv
import io
import json
import re
import shutil
import subprocess
import time

from collect_open import blank, done, mark
from common import DATA, GzipCsv, NORM_FIELDS, log_status

BASE = "https://openstat.psa.gov.ph/PXWeb/api/v1/en/DB/2M/"
SERIES = [
    ("RP/", "retail_1990", None),
    ("2018NEW/", "retail_2018", None),
    ("WS/", "wholesale_1990", 2009),
    ("NWSNEW/", "wholesale_2010", None),
]
MONTHS = {
    "january": "01",
    "february": "02",
    "march": "03",
    "april": "04",
    "may": "05",
    "june": "06",
    "july": "07",
    "august": "08",
    "september": "09",
    "october": "10",
    "november": "11",
    "december": "12",
}
UNIT = re.compile(r"(\d+(?:\.\d+)?)\s*(kg|g|l|ml|pc|piece)s?\s*$", re.I)


def curl(url: str, body: str | None = None) -> bytes:
    command = ["curl.exe", "-L", "--fail", "--max-time", "180", "-A", "Mozilla/5.0", "-s"]
    if body is not None:
        command += ["-H", "Content-Type: application/json", "--data-binary", body]
    command.append(url)
    result = subprocess.run(command, capture_output=True)
    if result.returncode != 0:
        err = result.stderr.decode("utf-8", "replace").strip().splitlines()
        raise RuntimeError(err[-1] if err else f"curl {result.returncode}")
    return result.stdout


def decode(raw: bytes) -> str:
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252")


def price_str(value: str) -> str:
    text = value.strip().strip('"').replace(",", "")
    if text in {"", "-", ".", "..", "...", "…", "x"}:
        return ""
    try:
        number = float(text)
    except ValueError:
        return ""
    if number <= 0:
        return ""
    return f"{number:.4f}".rstrip("0").rstrip(".")


def stamp_of(name: str) -> str:
    parts = name.replace("-", " ").split()
    if any(part.lower() == "annual" for part in parts):
        return ""
    year = next((part for part in parts if len(part) == 4 and part.isdigit()), "")
    month = ""
    for part in parts:
        low = part.lower()
        if low in MONTHS:
            month = MONTHS[low]
        elif len(part) == 3 and part[0] in "Mm" and part[1:].isdigit():
            month = part[1:].zfill(2)
    if not year or not month:
        return ""
    return f"{year}-{month}-01"


def unit_of(product: str) -> str:
    match = UNIT.search(product.strip())
    if not match:
        return ""
    amount = match.group(1)
    kind = match.group(2).lower()
    if kind == "piece":
        kind = "pc"
    if amount in {"1", "1.0"}:
        return f"1 {kind}"
    return f"{amount} {kind}"


def slug(title: str) -> str:
    group = title.split(":", 1)[0].strip().lower()
    return re.sub(r"[^a-z0-9]+", "_", group).strip("_")


def disk_ok() -> bool:
    return shutil.disk_usage("D:\\").free >= 250 * 1024 * 1024


def write_table(url: str, dest_name: str, category: str, year_through: int | None) -> None:
    dest = DATA / "PH" / dest_name
    if done(dest):
        log_status("ph_more_skip", {"file": dest_name})
        return
    if not disk_ok():
        log_status("ph_more_disk", {"file": dest_name})
        return
    meta = json.loads(decode(curl(url)))
    year = next(item for item in meta["variables"] if item["code"].lower() == "year")
    out = GzipCsv(dest, NORM_FIELDS)
    failed = False
    try:
        for code, label in zip(year["values"], year["valueTexts"]):
            if not str(label).isdigit():
                continue
            if year_through is not None and int(label) > year_through:
                continue
            query = {
                "query": [
                    {
                        "code": item["code"],
                        "selection": {
                            "filter": "item" if item["code"].lower() == "year" else "all",
                            "values": [code] if item["code"].lower() == "year" else ["*"],
                        },
                    }
                    for item in meta["variables"]
                ],
                "response": {"format": "csv"},
            }
            try:
                text = decode(curl(url, json.dumps(query)))
            except Exception as exc:
                failed = True
                log_status("ph_more_year_fail", {"file": dest_name, "year": label, "error": type(exc).__name__})
                continue
            reader = csv.reader(io.StringIO(text))
            header = [name.strip().strip('"') for name in next(reader)]
            columns = [(index, stamp) for index, name in enumerate(header) if (stamp := stamp_of(name))]
            if not columns:
                raise RuntimeError(f"unexpected header {header[:4]}")
            written = 0
            for row in reader:
                if len(row) < len(header):
                    continue
                region = row[0].strip().strip('"').lstrip(".").strip()
                product = " ".join(row[1].strip().strip('"').split())
                if not region or not product:
                    continue
                unit = unit_of(product)
                for index, when in columns:
                    amount = price_str(row[index])
                    if not amount:
                        continue
                    item = blank()
                    item.update(
                        {
                            "country": "PH",
                            "currency": "PHP",
                            "chain": "Philippine Statistics Authority",
                            "region": region,
                            "category": category,
                            "product": product,
                            "unit": unit,
                            "regular_price": amount,
                            "valid_from": when,
                            "price_kind": "weekly_observed",
                            "source": "psa",
                            "source_url": url,
                        }
                    )
                    out.write(item)
                    written += 1
            log_status("ph_more_year", {"file": dest_name, "year": label, "rows": written})
            time.sleep(0.15)
        if out.rows == 0 or failed:
            raise RuntimeError(f"incomplete {dest_name}")
    except Exception:
        out.abort()
        raise
    out.close()
    mark(dest)
    log_status("ph_more_done", {"file": dest_name, "rows": out.rows})


def main() -> None:
    for folder, series, year_through in SERIES:
        if not disk_ok():
            log_status("ph_more_disk", {"series": series})
            return
        listing = json.loads(decode(curl(BASE + folder)))
        for item in listing:
            if item.get("type") != "t":
                continue
            title = item.get("text") or item["id"]
            name = f"{series}_{slug(title)}.csv.gz"
            url = BASE + folder + item["id"]
            try:
                write_table(url, name, title.split(":", 1)[0].strip(), year_through)
            except Exception as exc:
                log_status(
                    "ph_more_fail",
                    {"file": name, "error": type(exc).__name__, "detail": str(exc)[:180]},
                )


if __name__ == "__main__":
    main()
