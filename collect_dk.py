"""Denmark household electricity and natural-gas prices.

Statistics Denmark publishes kroner per kilowatt-hour and per cubic metre,
including VAT. Farm-gate prices and price indexes are not saved.
"""

from __future__ import annotations

import csv
import io

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

API = "https://api.statbank.dk/v1/data"
TABLES = [
    ("ENERGI1", "Electricity", "KWH", "1 kWh"),
    ("ENERGI3", "Natural gas", "M3", "1 m3"),
]


def period(label: str) -> tuple[str, str]:
    text = label.strip().strip('"')
    if len(text) == 6 and text[4] == "H" and text[:4].isdigit() and text[5] in "12":
        year = text[:4]
        if text[5] == "1":
            return f"{year}-01-01", f"{year}-06-30"
        return f"{year}-07-01", f"{year}-12-31"
    return "", ""


def price_str(value: str) -> str:
    raw = value.strip().strip('"')
    if raw.count(",") == 1 and raw.count(".") >= 1:
        raw = raw.replace(".", "").replace(",", ".")
    elif raw.count(",") == 1:
        raw = raw.replace(",", ".")
    if raw in {"", ".", "..", "..."}:
        return ""
    try:
        number = float(raw)
    except ValueError:
        return ""
    if number <= 0:
        return ""
    return f"{number:.4f}".rstrip("0").rstrip(".")


def fetch(http, table: str, unit_code: str) -> str:
    query = {
        "table": table,
        "lang": "en",
        "format": "CSV",
        "variables": [
            {"code": "AARSFORBRUG", "values": ["*"]},
            {"code": "PRISDEFINITION", "values": ["22"]},
            {"code": "ENERGIENHED", "values": [unit_code]},
            {"code": "Tid", "values": ["*"]},
        ],
    }
    response = http.post(API, json=query, timeout=60)
    response.raise_for_status()
    return response.content.decode("utf-8-sig")


def main() -> None:
    dest = DATA / "DK" / "energy_prices.csv.gz"
    if done(dest):
        log_status("dk_skip", {"path": str(dest)})
        return
    http = session()
    out = GzipCsv(dest, NORM_FIELDS)
    try:
        for table, product, unit_code, unit in TABLES:
            text = fetch(http, table, unit_code)
            sample = text.splitlines()[0]
            delimiter = ";" if sample.count(";") >= sample.count(",") else ","
            reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
            fields = {name.lower(): name for name in (reader.fieldnames or [])}
            time_key = next(fields[key] for key in fields if "time" in key or key == "tid")
            value_key = next(fields[key] for key in fields if key in {"indhold", "value", "contents"})
            band_key = next((fields[key] for key in fields if "consumption" in key or "årsforbrug" in key or "aarsforbrug" in key), "")
            written = 0
            for row in reader:
                start, end = period(row.get(time_key, ""))
                amount = price_str(row.get(value_key, ""))
                if not start or not amount:
                    continue
                item = blank()
                item.update(
                    {
                        "country": "DK",
                        "currency": "DKK",
                        "chain": "Statistics Denmark",
                        "region": "Denmark",
                        "product": product,
                        "category": (row.get(band_key, "") if band_key else "").strip().strip('"'),
                        "unit": unit,
                        "regular_price": amount,
                        "valid_from": start,
                        "valid_to": end,
                        "price_kind": "weekly_observed",
                        "source": "dst",
                        "source_url": f"https://api.statbank.dk/v1/tableinfo/{table}",
                    }
                )
                out.write(item)
                written += 1
            if written == 0:
                raise RuntimeError(text[:300])
            log_status("dk_table", {"table": table, "rows": written})
        out.close()
        mark(dest)
        log_status("dk_done", {"rows": out.rows})
    except Exception:
        out.abort()
        raise


if __name__ == "__main__":
    main()
