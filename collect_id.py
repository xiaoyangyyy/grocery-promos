"""Indonesia provincial commodity prices from the public CSV."""

import csv
import io

import requests

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

URL = "https://app.mbgindonesia.id/api/public/commodity-prices/csv?start_date=2026-11-01&end_date=2026-11-27"


def collect_id(s: requests.Session) -> None:
    dest = DATA / "ID" / "commodity_prices.csv.gz"
    if done(dest):
        log_status("id_skip", {"path": str(dest)})
        return
    raw = s.get(URL, timeout=60)
    raw.raise_for_status()
    text = raw.content.decode("utf-8-sig")
    writer = GzipCsv(dest, NORM_FIELDS)
    try:
        for row in csv.DictReader(io.StringIO(text)):
            price = (row.get("Harga (Rp)") or "").strip()
            product = (row.get("Komoditas") or "").strip()
            if not price or not product:
                continue
            out = blank()
            out.update(
                {
                    "country": "ID",
                    "currency": "IDR",
                    "chain": "harga pangan",
                    "region": (row.get("Provinsi") or "").strip(),
                    "product": product,
                    "category": (row.get("Kategori") or "").strip(),
                    "unit": (row.get("Satuan") or "").strip(),
                    "regular_price": price,
                    "valid_from": (row.get("Tanggal") or "").strip(),
                    "price_kind": "shelf",
                    "source": "mbgindonesia",
                    "source_url": URL,
                }
            )
            writer.write(out)
    except Exception:
        writer.abort()
        raise
    writer.close()
    mark(dest)
    log_status("id_done", {"rows": writer.rows, "path": str(dest)})


def main() -> None:
    collect_id(session())


if __name__ == "__main__":
    main()
