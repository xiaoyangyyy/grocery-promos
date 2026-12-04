"""France posted fuel prices at service stations.

The government open-data snapshot lists each station and the pump price
of each fuel. It is a current file, not a price index.
"""

from __future__ import annotations

import io
import zipfile
from xml.etree import ElementTree as ET

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

URL = "https://donnees.roulez-eco.fr/opendata/instantane"


def clean(value) -> str:
    return " ".join(str(value or "").split())


def price_str(value: str) -> str:
    text = clean(value).replace(",", ".")
    if not text:
        return ""
    try:
        number = float(text)
    except ValueError:
        return ""
    if number <= 0:
        return ""
    return f"{number:.4f}".rstrip("0").rstrip(".")


def main() -> None:
    dest = DATA / "FR" / "fuel_prices.csv.gz"
    if done(dest):
        log_status("fr_skip", {"path": str(dest)})
        return
    http = session()
    response = http.get(URL, timeout=60)
    response.raise_for_status()
    book = zipfile.ZipFile(io.BytesIO(response.content))
    name = next(n for n in book.namelist() if n.lower().endswith(".xml"))
    out = GzipCsv(dest, NORM_FIELDS)
    stations = 0
    products = set()
    try:
        for _event, station in ET.iterparse(io.BytesIO(book.read(name)), events=("end",)):
            if station.tag != "pdv":
                continue
            stations += 1
            address = clean(next((c.text for c in station if c.tag == "adresse"), ""))
            city = clean(next((c.text for c in station if c.tag == "ville"), ""))
            brand = clean(next((c.text for c in station if c.tag == "enseigne"), ""))
            postal = clean(station.attrib.get("cp", ""))
            region = f"{city} {postal}".strip()
            for price in station.findall("prix"):
                amount = price_str(price.attrib.get("valeur", ""))
                product = clean(price.attrib.get("nom", ""))
                updated = clean(price.attrib.get("maj", ""))[:10]
                if not amount or not product or len(updated) != 10:
                    continue
                products.add(product)
                item = blank()
                item.update(
                    {
                        "country": "FR",
                        "currency": "EUR",
                        "chain": brand or "prix-carburants",
                        "store_id": clean(station.attrib.get("id", "")),
                        "store_name": address,
                        "region": region,
                        "barcode": clean(price.attrib.get("id", "")),
                        "product": product,
                        "unit": "1 litre",
                        "regular_price": amount,
                        "valid_from": updated,
                        "price_kind": "shelf",
                        "source": "prix-carburants",
                        "source_url": URL,
                    }
                )
                out.write(item)
            station.clear()
        out.close()
        mark(dest)
        log_status(
            "fr_done",
            {"rows": out.rows, "stations": stations, "products": sorted(products)},
        )
    except Exception:
        out.abort()
        raise


if __name__ == "__main__":
    main()
