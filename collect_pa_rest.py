"""Panama months the first pass missed: 2020 store files, and 2019 if CSV."""

import time

import requests

from collect_open import blank, done, load_bytes, mark, num, session
from collect_pa import _csv_urls, _decode, _rows, _when
from common import DATA, GzipCsv, NORM_FIELDS, log_status

PAGES = [
    "https://data.amerigeoss.org/dataset/acodeco-precios-de-productos-de-cba-febrero-2020",
    "https://data.amerigeoss.org/dataset/precios-de-productos-de-cba-marzo-y-abril-2019",
]


def _html(s: requests.Session, url: str) -> str:
    last = ""
    for _ in range(4):
        try:
            resp = s.get(url, timeout=40)
            if resp.status_code == 200:
                return resp.text
            last = str(resp.status_code)
        except Exception as exc:
            last = str(exc)[:160]
        time.sleep(2)
    log_status("pa_rest_page_fail", {"page": url, "error": last})
    return ""


def collect_pa_rest(s: requests.Session) -> None:
    dest = DATA / "PA" / "supermarket_prices_2019_2020.csv.gz"
    if done(dest):
        log_status("pa_rest_skip", {"path": str(dest)})
        return
    urls = []
    for page in PAGES:
        html = _html(s, page)
        found = [url for url in _csv_urls(html) if "prom" not in url.lower()]
        log_status("pa_rest_page", {"page": page.rsplit("/", 1)[-1], "csv": len(found)})
        urls.extend(found)
    urls = sorted(set(urls))
    if not urls:
        log_status("pa_rest_empty", {})
        return
    writer = GzipCsv(dest, NORM_FIELDS)
    try:
        for url in urls:
            table = _rows(_decode(load_bytes(s, url)))
            if not table:
                continue
            product_key = next((key for key in table[0] if key and key.lower().startswith("producto")), "")
            unit_key = next((key for key in table[0] if key and key.lower().startswith("medida")), "")
            if not product_key:
                log_status("pa_rest_skip_file", {"file": url.rsplit("/", 1)[-1]})
                continue
            stores = [key for key in table[0] if key and key not in {product_key, unit_key}]
            when = _when(url)
            for row in table:
                product = (row.get(product_key) or "").strip()
                if not product:
                    continue
                controlled = "*" in product
                for store in stores:
                    price = num((row.get(store) or "").strip())
                    if not price:
                        continue
                    try:
                        float(price)
                    except ValueError:
                        continue
                    out = blank()
                    out.update(
                        {
                            "country": "PA",
                            "currency": "PAB",
                            "chain": store.strip(),
                            "store_name": store.strip(),
                            "region": "Ciudad de Panama",
                            "product": product.replace("*", "").strip(),
                            "unit": (row.get(unit_key) or "").strip(),
                            "regular_price": price,
                            "promo_text": "precio controlado" if controlled else "",
                            "valid_from": when,
                            "price_kind": "shelf",
                            "source": "acodeco",
                            "source_url": url,
                        }
                    )
                    writer.write(out)
            log_status("pa_rest_file", {"file": url.rsplit("/", 1)[-1], "rows": writer.rows})
    except Exception:
        writer.abort()
        raise
    writer.close()
    mark(dest)
    log_status("pa_rest_done", {"files": len(urls), "rows": writer.rows})


def main() -> None:
    collect_pa_rest(session())


if __name__ == "__main__":
    main()
