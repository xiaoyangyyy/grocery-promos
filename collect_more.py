"""More public grocery price files: Hungary, Bulgaria's newest day, Romania.

Uses the same public pages a browser loads. Stops on HTTP 403.
"""

from __future__ import annotations

import csv
import io
import json
import time
import zipfile
from pathlib import Path
from urllib.parse import quote

import requests

from collect_open import blank, done, load_bytes, mark, num, read_table, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

HU_API = "https://arfigyelo.gvh.hu/api"
RO_API = "https://monitorulpreturilor.info/pmonsvc/Retail"
RO_CITIES = "https://raw.githubusercontent.com/romania/localitati/master/orase.csv"
BG_PAGE = "https://kolkostruva.bg/opendata"
BG_HAVE = {f"2026-11-{day:02d}" for day in range(14, 28)}


def _get_json(s: requests.Session, url: str, params=None, attempts: int = 6):
    last = None
    for attempt in range(1, attempts + 1):
        try:
            response = s.get(url, params=params, timeout=50)
            if response.status_code == 403:
                raise RuntimeError(f"403 {url}")
            if response.status_code == 404:
                return {}
            response.raise_for_status()
            return response.json()
        except RuntimeError:
            raise
        except Exception as exc:
            last = exc
            log_status("retry", {"label": url[-80:], "attempt": attempt, "error": str(exc)[:180]})
            time.sleep(min(4 * attempt, 20))
    raise last


def _money(value) -> str:
    if value is None or value == "":
        return ""
    if isinstance(value, float):
        return f"{value:.4f}".rstrip("0").rstrip(".")
    return num(str(value))


def _leaves(nodes, acc):
    for node in nodes or []:
        kids = node.get("categoryNodes") or []
        if kids:
            _leaves(kids, acc)
        else:
            acc.append(node)


def collect_hu(s: requests.Session) -> None:
    dest = DATA / "HU" / "chain_prices.csv.gz"
    if done(dest):
        log_status("hu_skip", {"path": str(dest)})
        return
    s.headers["Accept"] = "application/json"
    s.headers["Referer"] = "https://arfigyelo.gvh.hu/"
    categories = _get_json(s, HU_API + "/categories").get("categories") or []
    leaves = []
    _leaves(categories, leaves)
    chains = {
        row["uuid"]: row.get("name") or ""
        for row in (_get_json(s, HU_API + "/chain-stores").get("chainStores") or [])
    }
    shops = {}
    by_chain = {}
    for shop in _get_json(s, HU_API + "/shops").get("shops") or []:
        shops[shop["uuid"]] = shop
        by_chain.setdefault(shop.get("chainStoreUuid") or "", []).append(shop["uuid"])
    log_status("hu_meta", {"categories": len(leaves), "chains": len(chains), "shops": len(shops)})
    writer = GzipCsv(dest, NORM_FIELDS)
    try:
        for leaf in leaves:
            rows_before = writer.rows
            offset = 0
            seen = set()
            while True:
                payload = _get_json(
                    s,
                    f"{HU_API}/products-by-category/{leaf['id']}",
                    params={"limit": 100, "offset": offset},
                )
                batch = payload.get("products") or []
                fresh = [row for row in batch if row.get("id") not in seen]
                for row in fresh:
                    seen.add(row.get("id"))
                    _write_hu_product(s, writer, row, leaf, chains, shops, by_chain)
                offset += len(batch)
                count = payload.get("count") or 0
                if not fresh or not batch or offset >= count:
                    break
            log_status("hu_category", {"id": leaf["id"], "name": leaf.get("name"), "rows": writer.rows - rows_before})
    except Exception:
        writer.abort()
        raise
    writer.close()
    mark(dest)
    log_status("hu_done", {"rows": writer.rows, "path": str(dest)})


def _write_hu_product(s, writer, product, leaf, chains, shops, by_chain) -> None:
    barcode = str(product.get("id") or "")
    unit = " ".join(part for part in (str(product.get("packaging") or ""), product.get("unit") or "") if part)
    for chain in product.get("pricesOfChainStores") or []:
        chain_id = chain.get("id") or ""
        chain_name = chain.get("name") or chains.get(chain_id, "")
        if chain.get("priceSameEverywhere", True):
            _write_hu_price(writer, product, leaf, chain_name, "", "", "", chain.get("prices") or [], barcode, unit)
            continue
        shop_ids = by_chain.get(chain_id) or []
        wrote = False
        for start in range(0, len(shop_ids), 70):
            chunk = shop_ids[start : start + 70]
            url = HU_API + "/product/" + quote(barcode) + "/shop/" + ",".join(chunk)
            try:
                payload = _get_json(s, url, attempts=3)
            except Exception as exc:
                log_status("hu_store_skip", {"product": barcode, "chain": chain_name, "error": str(exc)[:160]})
                continue
            for shop_price in payload.get("shops") or []:
                shop = shops.get(shop_price.get("shopUuid") or "", {})
                _write_hu_price(
                    writer,
                    product,
                    leaf,
                    chain_name,
                    shop_price.get("shopUuid") or "",
                    shop.get("address") or "",
                    shop.get("city") or "",
                    shop_price.get("prices") or [],
                    barcode,
                    unit,
                )
                wrote = True
        if not wrote:
            _write_hu_price(writer, product, leaf, chain_name, "", "", "", chain.get("prices") or [], barcode, unit)


def _write_hu_price(writer, product, leaf, chain, store_id, store_name, region, prices, barcode, unit) -> None:
    regular = ""
    promo = ""
    notes = []
    for price in prices or []:
        kind = (price.get("type") or "").upper()
        amount = _money(price.get("amount"))
        if not amount:
            continue
        if kind == "NORMAL":
            regular = amount
        elif kind == "DISCOUNTED":
            promo = amount
        else:
            notes.append(f"{kind} {amount}")
    if not regular and not promo:
        return
    out = blank()
    out.update(
        {
            "country": "HU",
            "currency": "HUF",
            "chain": chain,
            "store_id": store_id,
            "store_name": store_name,
            "region": region,
            "barcode": barcode,
            "product": product.get("name") or "",
            "category": leaf.get("name") or product.get("categoryPath") or "",
            "unit": unit,
            "regular_price": regular,
            "promo_price": promo,
            "promo_text": " ".join(notes),
            "valid_from": log_day(),
            "price_kind": "promo" if promo else "shelf",
            "source": "arfigyelo",
            "source_url": HU_API + "/products-by-category/" + str(leaf.get("id") or ""),
        }
    )
    writer.write(out)


def log_day() -> str:
    from common import utc_now

    return utc_now()[:10]


def collect_bg_update(s: requests.Session) -> None:
    s.headers["Accept"] = "*/*"
    page = s.get(BG_PAGE, timeout=60)
    page.raise_for_status()
    links = []
    for part in page.text.split('href="')[1:]:
        href = part.split('"', 1)[0]
        if "/opendata_files/" in href and href.endswith(".zip"):
            if href.startswith("/"):
                href = "https://kolkostruva.bg" + href
            links.append(href)
    have = set(BG_HAVE)
    for path in (DATA / "BG").glob("chain_prices_*.csv.gz.ok"):
        have.add(path.name.replace("chain_prices_", "").replace(".csv.gz.ok", ""))
    for url in sorted(set(links)):
        day = url.rsplit("/", 1)[-1].replace(".zip", "")
        if day in have:
            continue
        dest = DATA / "BG" / f"chain_prices_{day}.csv.gz"
        if done(dest):
            continue
        log_status("bg_new_day", {"day": day})
        writer = GzipCsv(dest, NORM_FIELDS)
        try:
            raw = load_bytes(s, url)
            with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                for name in zf.namelist():
                    if not name.lower().endswith(".csv"):
                        continue
                    chain = Path(name).name.split("_")[0].split(" (")[0].strip()
                    for row in read_table(zf.read(name), ","):
                        regular = num(row.get("Цена на дребно") or "")
                        promo = num(row.get("Цена в промоция") or "")
                        out = blank()
                        out.update(
                            {
                                "country": "BG",
                                "currency": "BGN",
                                "chain": chain,
                                "store_name": row.get("Търговски обект") or "",
                                "region": row.get("Населено място") or "",
                                "barcode": row.get("Код на продукта") or "",
                                "product": row.get("Наименование на продукта") or "",
                                "category": row.get("Категория") or "",
                                "regular_price": regular,
                                "promo_price": promo,
                                "valid_from": day,
                                "price_kind": "promo" if promo else "shelf",
                                "source": "kolkostruva-opendata",
                                "source_url": url,
                            }
                        )
                        writer.write(out)
        except Exception:
            writer.abort()
            raise
        writer.close()
        mark(dest)
        log_status("bg_new_done", {"day": day, "rows": writer.rows, "path": str(dest)})


def _ro_date(value: str) -> str:
    value = (value or "").strip()
    if len(value) >= 10 and value[2] == "." and value[5] == ".":
        day, month, year = value[:10].split(".")
        return f"{year}-{month}-{day}"
    return value


def _is_promo(text: str) -> bool:
    folded = (text or "").strip().lower()
    if not folded or folded.startswith("nu"):
        return False
    return "promo" in folded or folded in {"da", "true", "1", "yes"}


def _fold(text: str) -> str:
    table = str.maketrans(
        {
            "ă": "a",
            "â": "a",
            "î": "i",
            "ș": "s",
            "ş": "s",
            "ț": "t",
            "ţ": "t",
            "Ă": "a",
            "Â": "a",
            "Î": "i",
            "Ș": "s",
            "Ş": "s",
            "Ț": "t",
            "Ţ": "t",
        }
    )
    return " ".join(text.translate(table).casefold().split())


def _ro_cities(s: requests.Session) -> list[dict]:
    dest = DATA / "RO" / "orase.csv"
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        raw = load_bytes(s, RO_CITIES)
        dest.write_bytes(raw)
    rows = []
    for row in csv.DictReader(io.StringIO(dest.read_text(encoding="utf-8-sig"))):
        name = " ".join((row.get("NUME") or "").split())
        if not name:
            continue
        try:
            population = int((row.get("POPULATIE (in 2002)") or "0").replace(" ", "").replace(".", ""))
        except ValueError:
            population = 0
        capital = name == "Municipiul Bucuresti"
        if population >= 20000 or capital:
            rows.append({"name": name, "judet": (row.get("JUDET") or "").strip(), "population": population or 2000000})
    rows.sort(key=lambda item: -item["population"])
    return rows


def _pick_uat(items: list[dict], city: dict) -> dict | None:
    if not items or len(items) >= 20:
        return None
    wanted = _fold(city["name"])
    county = _fold(city["judet"])
    named = [item for item in items if wanted in _fold(item.get("name") or "")]
    pool = named or items
    for item in pool:
        if county and county in _fold(item.get("name") or ""):
            return item
    if len(pool) == 1:
        return pool[0]
    return None


def _resolve_uats(s: requests.Session, cities: list[dict]) -> list[dict]:
    cache_path = DATA / "RO" / "uats.json"
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}
    resolved = []
    seen = set()
    for city in cities:
        key = city["name"] + "|" + city["judet"]
        record = cache.get(key)
        if not record:
            chosen = None
            for query in (city["name"], "Municipiul " + city["name"]):
                payload = _get_json(s, RO_API + "/GetUATByName?uatname=" + quote(query))
                chosen = _pick_uat(payload.get("Items") or [], city)
                time.sleep(0.15)
                if chosen:
                    break
            record = None
            if chosen:
                record = {
                    "id": chosen["id"],
                    "uat": chosen.get("name") or "",
                    "city": city["name"],
                    "judet": city["judet"],
                }
            cache[key] = record
            cache_path.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
        if record and record["id"] not in seen:
            seen.add(record["id"])
            resolved.append(record)
    log_status("ro_uats", {"cities": len(cities), "matched": len(resolved)})
    return resolved


def _ro_products(s: requests.Session) -> list[str]:
    cache_path = DATA / "RO" / "products.json"
    if cache_path.exists():
        return json.loads(cache_path.read_text(encoding="utf-8"))
    payload = _get_json(s, RO_API + "/GetCatalogProductsByNameNetworkOUG?")
    ids = [row["id"] for row in (payload.get("Items") or []) if row.get("id")]
    cache_path.write_text(json.dumps(ids), encoding="utf-8")
    log_status("ro_products", {"n": len(ids)})
    return ids


def _ro_networks(s: requests.Session) -> list[str]:
    payload = _get_json(s, RO_API + "/GetRetailNetworks")
    return [row.get("Id") or row.get("id") for row in (payload.get("Items") or []) if row.get("Id") or row.get("id")]


def _ro_stores(s: requests.Session, uat_id: str, product_ids: list[str], network: str | None):
    params = {"uatId": uat_id, "csvprodids": ",".join(product_ids)}
    if network:
        params["csvnetworkids"] = network
    payload = _get_json(s, RO_API + "/GetStoresForProductsByUat", params=params)
    return payload.get("Items") or []


def _write_ro_stores(writer, stores, region: str) -> None:
    for store in stores:
        address = (store.get("addr") or {}).get("addrstring") or ""
        for product in store.get("Products") or []:
            price = _money(product.get("price"))
            if not price:
                continue
            catalog = product.get("catprod") or {}
            category = ((catalog.get("prodcateg") or {}).get("name")) or product.get("retailcategname") or ""
            promo = _is_promo(str(product.get("promo") or ""))
            network_id = str(product.get("networkid") or "")
            chain = {
                "AUCHAN": "Auchan",
                "5940475006709": "Carrefour",
                "5948914999995": "Cora",
                "KAUFLAND": "Kaufland",
                "4055329000008": "Lidl",
                "5940475870003": "Mega Image",
                "PENNY": "Penny",
                "PROFI": "Profi",
                "SELGROS": "Selgros",
                "SUPECO": "Supeco",
            }.get(network_id) or (store.get("retailnetwork") or {}).get("name") or ""
            out = blank()
            out.update(
                {
                    "country": "RO",
                    "currency": "RON",
                    "chain": chain,
                    "store_id": str(product.get("storeid") or store.get("id") or ""),
                    "store_name": store.get("name") or address,
                    "region": region,
                    "barcode": str(catalog.get("id") or ""),
                    "product": catalog.get("name") or product.get("name") or "",
                    "brand": product.get("brand") or "",
                    "category": category,
                    "unit": product.get("unit") or "",
                    "regular_price": "" if promo else price,
                    "promo_price": price if promo else "",
                    "promo_text": product.get("promo") or "",
                    "valid_from": _ro_date(str(product.get("pricedate") or "")),
                    "price_kind": "promo" if promo else "shelf",
                    "source": "monitorulpreturilor",
                    "source_url": RO_API + "/GetStoresForProductsByUat",
                }
            )
            writer.write(out)


def collect_ro(s: requests.Session) -> None:
    s.headers["Accept"] = "application/json"
    s.headers["Referer"] = "https://monitorulpreturilor.info/"
    cities = _ro_cities(s)
    uats = _resolve_uats(s, cities)
    products = _ro_products(s)
    networks = _ro_networks(s)
    batches = [products[i : i + 40] for i in range(0, len(products), 40)]
    log_status("ro_plan", {"uats": len(uats), "products": len(products), "batches": len(batches), "chains": networks})
    for uat in uats:
        dest = DATA / "RO" / "cities" / f"{uat['id']}.csv.gz"
        if done(dest):
            log_status("ro_city_skip", {"uat": uat["uat"]})
            continue
        try:
            rows = _collect_ro_city(s, uat, batches, networks)
        except Exception as exc:
            log_status("ro_city_fail", {"uat": uat["uat"], "error": str(exc)[:220]})
            continue
        mark(dest)
        log_status("ro_city", {"uat": uat["uat"], "rows": rows, "path": str(dest)})


def _collect_ro_city(s, uat, batches, networks) -> int:
    probe = _ro_stores(s, uat["id"], batches[0], None)
    time.sleep(0.35)
    split = len(probe) >= 50
    if not split:
        chains = [None]
        seeded = {None: probe}
        rest = batches[1:]
    else:
        log_status("ro_split", {"uat": uat["uat"], "probe_stores": len(probe)})
        chains = networks
        seeded = {}
        rest = batches
    rows = 0
    for network in chains:
        label = network or "all"
        part = DATA / "RO" / "cities" / f"{uat['id']}__{label}.csv.gz"
        if done(part):
            continue
        writer = GzipCsv(part, NORM_FIELDS)
        try:
            if network in seeded:
                _write_ro_stores(writer, seeded[network], uat["uat"])
                todo = rest
            else:
                todo = batches
            for batch in todo:
                stores = _ro_stores(s, uat["id"], batch, network)
                if network is None and len(stores) >= 50:
                    log_status("ro_cap", {"uat": uat["uat"], "stores": len(stores)})
                _write_ro_stores(writer, stores, uat["uat"])
                time.sleep(0.35)
        except Exception:
            writer.abort()
            raise
        writer.close()
        mark(part)
        rows += writer.rows
        log_status("ro_chain", {"uat": uat["uat"], "chain": label, "rows": writer.rows})
    return rows


def main() -> None:
    s = session()
    for fn in (collect_hu, collect_bg_update, collect_ro):
        try:
            fn(s)
        except Exception as exc:
            log_status(fn.__name__ + "_fail", {"error": str(exc)[:400]})


if __name__ == "__main__":
    main()
