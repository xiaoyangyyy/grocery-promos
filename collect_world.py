"""Official item-level price files for countries not collected yet.

Malaysia PriceCatcher (daily premise x item) and Dominican Republic
ProConsumidor supermarket basket prices. Stops on HTTP 403.
"""

from __future__ import annotations

import csv
import io
from pathlib import Path

import requests

from collect_open import blank, done, download_file, load_bytes, mark, num, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

MY_ITEM = "https://storage.data.gov.my/pricecatcher/lookup_item.csv"
MY_PREMISE = "https://storage.data.gov.my/pricecatcher/lookup_premise.csv"
MY_MONTH = "https://storage.data.gov.my/pricecatcher/pricecatcher_{month}.csv"
DO_URL = "https://proconsumidor.gob.do/files/precios de productos de primera necesidad.csv"
TMP = Path(r"E:\grocery-tmp")

MONTHS = []
for year in range(2022, 2027):
    last = 11 if year == 2026 else 12
    for month in range(1, last + 1):
        MONTHS.append(f"{year}-{month:02d}")

DO_MONTHS = {
    "enero": "01",
    "febrero": "02",
    "marzo": "03",
    "abril": "04",
    "mayo": "05",
    "junio": "06",
    "julio": "07",
    "agosto": "08",
    "septiembre": "09",
    "setiembre": "09",
    "octubre": "10",
    "noviembre": "11",
    "diciembre": "12",
}


def _table(raw: bytes) -> list[dict]:
    text = raw.decode("utf-8-sig")
    return list(csv.DictReader(io.StringIO(text)))


def _my_lookups(s: requests.Session):
    items = {}
    for row in _table(load_bytes(s, MY_ITEM)):
        items[str(row.get("item_code") or "").strip()] = row
    premises = {}
    for row in _table(load_bytes(s, MY_PREMISE)):
        premises[str(row.get("premise_code") or "").strip()] = row
    log_status("my_lookups", {"items": len(items), "premises": len(premises)})
    return items, premises


def collect_my(s: requests.Session) -> None:
    items, premises = _my_lookups(s)
    TMP.mkdir(parents=True, exist_ok=True)
    for month in MONTHS:
        dest = DATA / "MY" / f"pricecatcher_{month}.csv.gz"
        if done(dest):
            log_status("my_skip", {"month": month})
            continue
        url = MY_MONTH.format(month=month)
        raw_path = TMP / "pricecatcher.csv"
        raw_path.unlink(missing_ok=True)
        try:
            download_file(s, url, raw_path)
            writer = GzipCsv(dest, NORM_FIELDS)
            try:
                with raw_path.open("r", encoding="utf-8-sig", newline="") as fh:
                    for row in csv.DictReader(fh):
                        code = str(row.get("item_code") or "").strip()
                        premise_code = str(row.get("premise_code") or "").strip()
                        item = items.get(code) or {}
                        premise = premises.get(premise_code) or {}
                        state = premise.get("state") or ""
                        district = premise.get("district") or ""
                        out = blank()
                        out.update(
                            {
                                "country": "MY",
                                "currency": "MYR",
                                "chain": (premise.get("premise_type") or "").strip(),
                                "store_id": premise_code,
                                "store_name": premise.get("premise") or "",
                                "region": ", ".join(part for part in (state, district) if part),
                                "barcode": code,
                                "product": item.get("item") or "",
                                "category": item.get("item_category") or "",
                                "unit": item.get("unit") or "",
                                "regular_price": num(row.get("price") or ""),
                                "valid_from": row.get("date") or "",
                                "price_kind": "shelf",
                                "promo_text": item.get("item_group") or "",
                                "source": "pricecatcher",
                                "source_url": url,
                            }
                        )
                        writer.write(out)
            except Exception:
                writer.abort()
                raise
            writer.close()
            mark(dest)
            log_status("my_month", {"month": month, "rows": writer.rows, "path": str(dest)})
        except Exception as exc:
            log_status("my_month_fail", {"month": month, "error": str(exc)[:220]})
        finally:
            raw_path.unlink(missing_ok=True)


def collect_do(s: requests.Session) -> None:
    dest = DATA / "DO" / "essential_prices.csv.gz"
    if done(dest):
        log_status("do_skip", {"path": str(dest)})
        return
    raw = load_bytes(s, DO_URL)
    text = raw.decode("utf-8-sig")
    lines = text.splitlines()
    start = 0
    for i, line in enumerate(lines):
        if line.lower().startswith("id;"):
            start = i
            break
    rows = list(csv.DictReader(io.StringIO("\n".join(lines[start:])), delimiter=";"))
    writer = GzipCsv(dest, NORM_FIELDS)
    try:
        for row in rows:
            year = (row.get("Año") or row.get("Ano") or "").strip()
            month_name = (row.get("Mes") or "").strip().lower()
            month = DO_MONTHS.get(month_name, "")
            valid = f"{year}-{month}" if year and month else year
            price = num((row.get("Precio") or "").replace(" ", ""))
            if not price:
                continue
            out = blank()
            out.update(
                {
                    "country": "DO",
                    "currency": "DOP",
                    "chain": (row.get("establecimiento") or "").strip(),
                    "product": (row.get("Producto") or "").strip(),
                    "unit": (row.get("Tipo") or "").strip(),
                    "regular_price": price,
                    "valid_from": valid,
                    "price_kind": "shelf",
                    "source": "proconsumidor",
                    "source_url": DO_URL,
                }
            )
            writer.write(out)
    except Exception:
        writer.abort()
        raise
    writer.close()
    mark(dest)
    log_status("do_done", {"rows": writer.rows, "path": str(dest)})


def main() -> None:
    s = session()
    collect_do(s)
    collect_my(s)


if __name__ == "__main__":
    main()
