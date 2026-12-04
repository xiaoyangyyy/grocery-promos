"""Georgia Geostat average retail prices, monthly from 2020.

The public prices portal lists every product. Each product history is one request.
"""

from __future__ import annotations

import time

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

BASE = "https://prices-api.geostat.ge"


def price_str(value) -> str:
    if value is None or isinstance(value, bool):
        return ""
    try:
        return f"{float(value):.4f}".rstrip("0").rstrip(".")
    except (TypeError, ValueError):
        return ""


def get_json(http, path: str):
    delay = 2
    last = None
    for _ in range(4):
        try:
            response = http.get(BASE + path, timeout=40)
            if response.status_code == 200:
                return response.json()
            last = f"{response.status_code}"
        except Exception as exc:
            last = str(exc)[:160]
        time.sleep(delay)
        delay = min(delay * 2, 20)
    raise RuntimeError(f"{path} {last}")


def main() -> None:
    dest = DATA / "GE" / "retail_prices.csv.gz"
    if done(dest):
        log_status("ge_skip", {})
        return
    http = session()
    products = get_json(http, "/api/avg-prices?year=2026&month=11")
    out = GzipCsv(dest, NORM_FIELDS)
    try:
        for index, product in enumerate(products):
            history = get_json(http, f"/api/product-history/{product['product_id']}")
            for point in history:
                price = price_str(point.get("price"))
                if not price:
                    continue
                item = blank()
                item.update(
                    {
                        "country": "GE",
                        "currency": "GEL",
                        "chain": "Geostat",
                        "region": "Georgia",
                        "barcode": str(product.get("product_id") or ""),
                        "product": product.get("product_name_en") or "",
                        "category": product.get("category_en") or "",
                        "unit": product.get("unit_of_measure_en") or "",
                        "regular_price": price,
                        "valid_from": f"{int(point['year']):04d}-{int(point['month']):02d}-01",
                        "price_kind": "weekly_observed",
                        "source": "geostat",
                        "source_url": f"{BASE}/api/product-history/{product['product_id']}",
                    }
                )
                out.write(item)
            if index % 25 == 0:
                log_status("ge_progress", {"index": index, "rows": out.rows})
            time.sleep(0.25)
        out.close()
    except Exception:
        out.abort()
        raise
    mark(dest)
    log_status("ge_done", {"products": len(products), "rows": out.rows})


if __name__ == "__main__":
    main()
