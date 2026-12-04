"""Philippine Statistics Authority retail prices of cereals.

Monthly prices are pesos per kilogram. The annual column is an average of
the months, so it is not stored again.
"""

from __future__ import annotations

import csv
import io
import json
import subprocess

from collect_open import blank, done, mark
from common import DATA, GzipCsv, NORM_FIELDS, log_status

URL = "https://openstat.psa.gov.ph/PXWeb/api/v1/en/DB/DB__2M__NRP/"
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


def unit_of(product: str) -> str:
    low = product.lower()
    if low.endswith("1 kg"):
        return "1 kg"
    return ""


def main() -> None:
    dest = DATA / "PH" / "cereal_retail_prices.csv.gz"
    if done(dest):
        log_status("ph_skip", {"path": str(dest)})
        return
    meta = json.loads(curl(URL).decode("utf-8-sig"))
    year = next(item for item in meta["variables"] if item["code"] == "year")
    out = GzipCsv(dest, NORM_FIELDS)
    try:
        for code, label in zip(year["values"], year["valueTexts"]):
            query = {
                "query": [
                    {
                        "code": item["code"],
                        "selection": {
                            "filter": "item" if item["code"] == "year" else "all",
                            "values": [code] if item["code"] == "year" else ["*"],
                        },
                    }
                    for item in meta["variables"]
                ],
                "response": {"format": "csv"},
            }
            text = curl(URL, json.dumps(query)).decode("utf-8-sig")
            reader = csv.reader(io.StringIO(text))
            header = [name.strip().strip('"') for name in next(reader)]
            columns = []
            for index, name in enumerate(header):
                parts = name.split()
                if len(parts) != 2 or not parts[0].isdigit():
                    continue
                month = MONTHS.get(parts[1].lower())
                if month:
                    columns.append((index, f"{parts[0]}-{month}-01"))
            if not columns:
                raise RuntimeError(f"unexpected header {header[:6]}")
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
                            "category": "Cereals",
                            "product": product,
                            "unit": unit,
                            "regular_price": amount,
                            "valid_from": when,
                            "price_kind": "weekly_observed",
                            "source": "psa",
                            "source_url": URL,
                        }
                    )
                    out.write(item)
                    written += 1
            log_status("ph_year", {"year": label, "rows": written})
        if out.rows == 0:
            raise RuntimeError("no Philippine cereal rows")
    except Exception:
        out.abort()
        raise
    out.close()
    mark(dest)
    log_status("ph_done", {"rows": out.rows, "path": str(dest)})


if __name__ == "__main__":
    main()
