"""Colombia published service-station fuel prices.

Two open tables from datos.gov.co. Prices are pesos per gallon, as published.
"""

from __future__ import annotations

import csv
import io
import re

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

DAILY = "https://www.datos.gov.co/api/views/x6id-4v3g/rows.csv?accessType=DOWNLOAD"
MONTHLY = "https://www.datos.gov.co/api/views/gjy9-tpph/rows.csv?accessType=DOWNLOAD"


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
    return f"{number:.4f}".rstrip("0").rstrip(".")


def day_of(value: str) -> str:
    text = (value or "").strip()
    iso = re.match(r"(\d{4})-(\d{2})-(\d{2})", text)
    if iso:
        return iso.group(0)
    # Socrata writes this column as month/day/year. The same row is 2015-01-02 in the JSON API.
    match = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", text)
    if not match:
        return ""
    month, day, year = match.groups()
    return f"{int(year):04d}-{int(month):02d}-{int(day):02d}"


def write_daily(http) -> None:
    dest = DATA / "CO" / "station_prices.csv.gz"
    if done(dest):
        return
    response = http.get(DAILY, timeout=90)
    response.raise_for_status()
    reader = csv.DictReader(io.StringIO(response.content.decode("utf-8-sig")))
    out = GzipCsv(dest, NORM_FIELDS)
    try:
        for row in reader:
            amount = price_str(row.get("precio") or "")
            product = " ".join((row.get("producto") or "").split())
            stamp = day_of(row.get("fecharegistro") or "")
            if not amount or not product or not stamp:
                continue
            item = blank()
            city = " ".join((row.get("municipionombre") or "").split())
            item.update(
                {
                    "country": "CO",
                    "currency": "COP",
                    "chain": " ".join((row.get("bandera") or "EDS").split()),
                    "store_name": " ".join((row.get("agente") or "").split()),
                    "region": city,
                    "product": product,
                    "unit": "1 gallon",
                    "regular_price": amount,
                    "valid_from": stamp,
                    "price_kind": "shelf",
                    "source": "datos.gov.co",
                    "source_url": DAILY,
                }
            )
            out.write(item)
        if out.rows == 0:
            raise RuntimeError("no Colombia daily rows")
        out.close()
        mark(dest)
        log_status("co_daily_done", {"rows": out.rows})
    except Exception:
        out.abort()
        raise


def write_monthly(http) -> None:
    dest = DATA / "CO" / "monthly_station_prices.csv.gz"
    if done(dest):
        return
    response = http.get(MONTHLY, timeout=90)
    response.raise_for_status()
    reader = csv.DictReader(io.StringIO(response.content.decode("utf-8-sig")))
    out = GzipCsv(dest, NORM_FIELDS)
    try:
        for row in reader:
            amount = price_str(row.get("Precio") or "")
            product = " ".join((row.get("Producto") or "").split())
            year = (row.get("Periodo") or "").strip()
            month = (row.get("Mes") or "").strip()
            if not amount or not product or not year.isdigit() or not month.isdigit():
                continue
            item = blank()
            item.update(
                {
                    "country": "CO",
                    "currency": "COP",
                    "chain": " ".join((row.get("Bandera") or "EDS").split()),
                    "store_name": " ".join((row.get("Nombre_comercial") or "").split()),
                    "region": " ".join((row.get("Municipio") or "").split()),
                    "product": product,
                    "unit": "1 gallon",
                    "regular_price": amount,
                    "valid_from": f"{int(year):04d}-{int(month):02d}-01",
                    "price_kind": "shelf",
                    "source": "datos.gov.co",
                    "source_url": MONTHLY,
                }
            )
            out.write(item)
        if out.rows == 0:
            raise RuntimeError("no Colombia monthly rows")
        out.close()
        mark(dest)
        log_status("co_monthly_done", {"rows": out.rows})
    except Exception:
        out.abort()
        raise


def main() -> None:
    http = session()
    write_daily(http)
    write_monthly(http)


if __name__ == "__main__":
    main()
