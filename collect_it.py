"""Italy posted fuel prices at service stations.

The Ministry publishes a daily price extract and a station register.
Self-service and attended prices are kept as separate rows.
"""

from __future__ import annotations

import csv
import io

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

PRICES = "https://www.mise.gov.it/images/exportCSV/prezzo_alle_8.csv"
STATIONS = "https://www.mise.gov.it/images/exportCSV/anagrafica_impianti_attivi.csv"


def decode(content: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    return content.decode("latin-1")


def table(content: bytes) -> list[dict]:
    lines = decode(content).splitlines()
    if lines and not lines[0].startswith("idImpianto"):
        lines = lines[1:]
    return list(csv.DictReader(lines, delimiter="|"))


def day(value: str) -> str:
    date = (value or "").strip().split(" ")[0]
    parts = date.split("/")
    if len(parts) != 3:
        return ""
    dd, mm, yyyy = parts
    if len(yyyy) != 4:
        return ""
    return f"{yyyy}-{mm.zfill(2)}-{dd.zfill(2)}"


def price_str(value: str) -> str:
    text = (value or "").strip().replace(",", ".")
    if not text:
        return ""
    try:
        number = float(text)
    except ValueError:
        return ""
    if number <= 0:
        return ""
    return f"{number:.4f}".rstrip("0").rstrip(".")


def unit_of(product: str) -> str:
    if "metano" in product.lower():
        return "1 kg"
    return "1 litre"


def main() -> None:
    dest = DATA / "IT" / "fuel_prices.csv.gz"
    if done(dest):
        log_status("it_skip", {"path": str(dest)})
        return
    http = session()
    prices = table(http.get(PRICES, timeout=60).content)
    stations = {
        row.get("idImpianto", ""): row
        for row in table(http.get(STATIONS, timeout=60).content)
    }
    out = GzipCsv(dest, NORM_FIELDS)
    products = set()
    try:
        for row in prices:
            amount = price_str(row.get("prezzo", ""))
            product = " ".join((row.get("descCarburante") or "").split())
            updated = day(row.get("dtComu", ""))
            station_id = (row.get("idImpianto") or "").strip()
            if not amount or not product or not updated or not station_id:
                continue
            station = stations.get(station_id, {})
            city = " ".join((station.get("Comune") or "").split())
            province = " ".join((station.get("Provincia") or "").split())
            brand = " ".join((station.get("Bandiera") or "").split())
            name = " ".join((station.get("Nome Impianto") or "").split())
            address = " ".join((station.get("Indirizzo") or "").split())
            products.add(product)
            item = blank()
            item.update(
                {
                    "country": "IT",
                    "currency": "EUR",
                    "chain": brand or "MISE",
                    "store_id": station_id,
                    "store_name": name or address,
                    "region": " ".join(part for part in (city, province) if part),
                    "product": product,
                    "unit": unit_of(product),
                    "regular_price": amount,
                    "promo_text": "self" if (row.get("isSelf") or "").strip() == "1" else "served",
                    "valid_from": updated,
                    "price_kind": "shelf",
                    "source": "mise",
                    "source_url": PRICES,
                }
            )
            out.write(item)
        out.close()
        mark(dest)
        log_status("it_done", {"rows": out.rows, "products": sorted(products), "stations": len(stations)})
    except Exception:
        out.abort()
        raise


if __name__ == "__main__":
    main()
