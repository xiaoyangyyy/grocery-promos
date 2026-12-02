"""Ireland CSO national average prices, item by month."""

import csv
import io

import requests

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

TABLES = {
    "CPM12": "https://ws.cso.ie/public/api.restful/PxStat.Data.Cube_API.ReadDataset/CPM12/CSV/1.0/en",
    "CPM04": "https://ws.cso.ie/public/api.restful/PxStat.Data.Cube_API.ReadDataset/CPM04/CSV/1.0/en",
}


def _month(code: str, label: str) -> str:
    code = (code or "").strip()
    if len(code) == 6 and code.isdigit():
        return f"{code[:4]}-{code[4:]}"
    return (label or "").strip()


def collect_ie(s: requests.Session) -> None:
    dest = DATA / "IE" / "average_prices.csv.gz"
    if done(dest):
        log_status("ie_skip", {"path": str(dest)})
        return
    writer = GzipCsv(dest, NORM_FIELDS)
    try:
        for table, url in TABLES.items():
            resp = s.get(url, timeout=90)
            resp.raise_for_status()
            text = resp.content.decode("utf-8-sig")
            for row in csv.DictReader(io.StringIO(text)):
                price = (row.get("VALUE") or "").strip()
                product = ""
                for key, value in row.items():
                    if key and "consumer item" in key.lower() and not key[:1].isdigit() and "C0" not in key:
                        product = (value or "").strip()
                if not product:
                    product = (row.get("Consumer Item") or "").strip()
                if not price or not product:
                    continue
                code = ""
                for key, value in row.items():
                    if key and key.startswith("C0"):
                        code = (value or "").strip()
                unit = (row.get("UNIT") or "").strip()
                if unit.lower() in {"euro", "eur"}:
                    unit = ""
                out = blank()
                out.update(
                    {
                        "country": "IE",
                        "currency": "EUR",
                        "chain": "CSO",
                        "region": "Ireland",
                        "barcode": code,
                        "product": product,
                        "unit": unit,
                        "regular_price": price,
                        "valid_from": _month(row.get("TLIST(M1)") or "", row.get("Month") or ""),
                        "price_kind": "weekly_observed",
                        "source": "cso",
                        "source_url": url,
                        "promo_text": table,
                    }
                )
                writer.write(out)
            log_status("ie_table", {"table": table, "rows": writer.rows})
    except Exception:
        writer.abort()
        raise
    writer.close()
    mark(dest)
    log_status("ie_done", {"rows": writer.rows, "path": str(dest)})


def main() -> None:
    collect_ie(session())


if __name__ == "__main__":
    main()
