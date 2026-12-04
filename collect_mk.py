"""North Macedonia household electricity prices, denars per kWh.

Official statistical office tables. Only the published household price
including VAT is kept. Industry prices and cost components are left out.
"""

from __future__ import annotations

import csv
import io
import json
import subprocess

from collect_open import blank, done, mark
from common import DATA, GzipCsv, NORM_FIELDS, log_status

TABLES = [
    (
        "https://makstat.stat.gov.mk/PXWeb/api/v1/en/MakStat/Ceni/CeniEnergija/ElektricnaEnergija/125_Ene_Mk_CeniEEDpol_do2016_ang.px",
        "electricity_to_2016",
        "household electricity",
        "1 kWh",
    ),
    (
        "https://makstat.stat.gov.mk/PXWeb/api/v1/en/MakStat/Ceni/CeniEnergija/ElektricnaEnergija/126_Ene_Mk_CeniEEDpol_ml.px",
        "electricity",
        "household electricity",
        "1 kWh",
    ),
    (
        "https://makstat.stat.gov.mk/PXWeb/api/v1/en/MakStat/Ceni/CeniEnergija/PrirodenGas/325_Ene_Mk_CeniGasNm3Dpol_ml.px",
        "natural_gas",
        "household natural gas",
        "1 nm3",
    ),
]


def curl_json(url: str, body: str | None = None) -> bytes:
    command = ["curl.exe", "-L", "--fail", "--max-time", "90", "-A", "Mozilla/5.0", "-s"]
    if body is not None:
        command += ["-H", "Content-Type: application/json", "--data-binary", body]
    command.append(url)
    result = subprocess.run(command, capture_output=True)
    if result.returncode != 0:
        err = result.stderr.decode("utf-8", "replace").strip().splitlines()
        raise RuntimeError(err[-1] if err else f"curl {result.returncode}")
    return result.stdout


def price_str(value: str) -> str:
    text = value.strip().strip('"').replace(" ", "").replace(",", ".")
    if text in {"", "-", ".", "..", "...", "…", "x"}:
        return ""
    try:
        number = float(text)
    except ValueError:
        return ""
    if number <= 0:
        return ""
    return f"{number:.4f}".rstrip("0").rstrip(".")


def half_start(label: str) -> str:
    text = label.strip()
    if len(text) == 6 and text[4] == "H" and text[:4].isdigit():
        month = "01" if text[5] == "1" else "07"
        return f"{text[:4]}-{month}-01"
    return ""


def main() -> None:
    dest = DATA / "MK" / "electricity_prices.csv.gz"
    if done(dest):
        log_status("mk_skip", {"path": str(dest)})
        return
    out = GzipCsv(dest, NORM_FIELDS)
    try:
        for url, label, product, unit in TABLES:
            meta = curl_json(url)
            variables = json.loads(meta.decode("utf-8-sig"))["variables"]
            codes = [item["code"] for item in variables]
            query = {
                "query": [
                    {"code": code, "selection": {"filter": "all", "values": ["*"]}}
                    for code in codes
                ],
                "response": {"format": "csv"},
            }
            raw = curl_json(url, json.dumps(query))
            text = raw.decode("utf-8-sig")
            sample = text.splitlines()[0] if text else ""
            delimiter = ";" if sample.count(";") >= sample.count(",") else ","
            reader = csv.reader(io.StringIO(text), delimiter=delimiter)
            header = [name.strip().strip('"') for name in next(reader)]
            price_cols = []
            for index, name in enumerate(header):
                if index == 0 or "vat included" not in name.lower():
                    continue
                when = half_start(name.split()[0])
                if when:
                    price_cols.append((index, when))
            if not price_cols:
                raise RuntimeError(f"no VAT-included columns in {label}: {header[:4]}")
            written = 0
            for row in reader:
                if len(row) != len(header):
                    continue
                band = row[0].strip().strip('"')
                if not band:
                    continue
                for index, when in price_cols:
                    amount = price_str(row[index])
                    if not amount:
                        continue
                    item = blank()
                    item.update(
                        {
                            "country": "MK",
                            "currency": "MKD",
                            "chain": "Statistical Office",
                            "region": "North Macedonia",
                            "product": f"{product}, {band}",
                            "unit": unit,
                            "regular_price": amount,
                            "valid_from": when,
                            "price_kind": "weekly_observed",
                            "source": "makstat",
                            "source_url": url,
                        }
                    )
                    out.write(item)
                    written += 1
            log_status("mk_table", {"file": label, "rows": written})
        if out.rows == 0:
            raise RuntimeError("no Macedonia electricity rows")
    except Exception:
        out.abort()
        raise
    out.close()
    mark(dest)
    log_status("mk_done", {"rows": out.rows, "path": str(dest)})


if __name__ == "__main__":
    main()
