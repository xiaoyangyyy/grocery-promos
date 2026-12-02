"""Download public supermarket price files that this network can read.

Skipped on purpose when the server returns 403 or an access-denied page:
Argentina SEPA and Mexico PROFECO were blocked from here. No bypass.
"""

from __future__ import annotations

import csv
import io
import json
import time
import zipfile
from pathlib import Path

import requests

from common import DATA, GzipCsv, NORM_FIELDS, log_status, utc_now

H = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "*/*",
}

CL_URLS = [
    "https://datos.odepa.gob.cl/dataset/d4646b7f-0d2e-4567-b6fa-932b1a6bb3f3/resource/9f885df4-afeb-4b75-8bab-9334f79db00f/download/precio_consumidor_2026.csv",
    "https://datos.odepa.gob.cl/dataset/d4646b7f-0d2e-4567-b6fa-932b1a6bb3f3/resource/eab239c4-e338-4cde-a9e0-7c4f27826030/download/precio_consumidor_2025.csv",
    "https://datos.odepa.gob.cl/dataset/d4646b7f-0d2e-4567-b6fa-932b1a6bb3f3/resource/5f773b96-6c3a-4017-b871-6340d779ea96/download/precio_consumidor_2024.csv",
    "https://datos.odepa.gob.cl/dataset/d4646b7f-0d2e-4567-b6fa-932b1a6bb3f3/resource/1a73ae5d-f4e2-4706-b2c3-e1e05a23fcb6/download/precio_consumidor_2023.csv",
    "https://datos.odepa.gob.cl/dataset/d4646b7f-0d2e-4567-b6fa-932b1a6bb3f3/resource/e9c3f2fc-9bb7-4f5f-a529-d1d60d7a61a5/download/precio_consumidor_2022.csv",
    "https://datos.odepa.gob.cl/dataset/d4646b7f-0d2e-4567-b6fa-932b1a6bb3f3/resource/554ea0ea-071e-4947-8c09-b871ff75da05/download/precio_consumidor_2021.csv",
    "https://datos.odepa.gob.cl/dataset/d4646b7f-0d2e-4567-b6fa-932b1a6bb3f3/resource/a3862e70-e683-493e-913c-a68d0268c972/download/precio_consumidor_2020.csv",
    "https://datos.odepa.gob.cl/dataset/d4646b7f-0d2e-4567-b6fa-932b1a6bb3f3/resource/4b3e90f8-6353-4d4b-83c5-ad71e09f9ac2/download/precio_consumidor_2019.csv",
    "https://datos.odepa.gob.cl/dataset/d4646b7f-0d2e-4567-b6fa-932b1a6bb3f3/resource/7b0d6880-cd64-452c-9866-da98df361ed3/download/precio_consumidor_2018.csv",
    "https://datos.odepa.gob.cl/dataset/d4646b7f-0d2e-4567-b6fa-932b1a6bb3f3/resource/46ef5c90-8036-4b91-98ce-be3fb1aa63f4/download/precio_consumidor_2017.csv",
    "https://datos.odepa.gob.cl/dataset/d4646b7f-0d2e-4567-b6fa-932b1a6bb3f3/resource/d27e1917-c005-4032-b433-4b8ff6c43e2a/download/precio_consumidor_2016.csv",
    "https://datos.odepa.gob.cl/dataset/d4646b7f-0d2e-4567-b6fa-932b1a6bb3f3/resource/c9cb178f-bf2f-440c-93a1-3cd783e29fdd/download/precio_consumidor_2015.csv",
    "https://datos.odepa.gob.cl/dataset/d4646b7f-0d2e-4567-b6fa-932b1a6bb3f3/resource/58faea42-a6b0-4947-9a52-3e38b217a190/download/precio_consumidor_2014.csv",
    "https://datos.odepa.gob.cl/dataset/d4646b7f-0d2e-4567-b6fa-932b1a6bb3f3/resource/23301e1a-7cad-44d3-be0f-d9ea7d6d2696/download/precio_consumidor_2013.csv",
    "https://datos.odepa.gob.cl/dataset/d4646b7f-0d2e-4567-b6fa-932b1a6bb3f3/resource/398bbc6a-31f0-431d-bbe4-ae259ae11d6f/download/precio_consumidor_2012.csv",
    "https://datos.odepa.gob.cl/dataset/d4646b7f-0d2e-4567-b6fa-932b1a6bb3f3/resource/27b2e7f6-c89a-4d92-9ce4-4dd30277651f/download/precio_consumidor_2011.csv",
    "https://datos.odepa.gob.cl/dataset/d4646b7f-0d2e-4567-b6fa-932b1a6bb3f3/resource/c73eda34-82dd-4c33-a6b3-e2297fe50298/download/precio_consumidor_2010.csv",
    "https://datos.odepa.gob.cl/dataset/d4646b7f-0d2e-4567-b6fa-932b1a6bb3f3/resource/5fa11f38-7733-48c0-bbdf-23e80f4e262c/download/precio_consumidor_2009.csv",
    "https://datos.odepa.gob.cl/dataset/d4646b7f-0d2e-4567-b6fa-932b1a6bb3f3/resource/0c3bb1cb-d52e-4c22-8c8a-e8451123afcd/download/precio_consumidor_2008.csv",
]

SUPER_TYPES = {"supermercado", "supermercado en línea", "supermercado en linea"}

UY_PRICES = "https://catalogodatos.gub.uy/dataset/c2edcd30-8a99-45da-b208-b76056de430e/resource/8226cb72-6ff0-4ed5-84a4-6eb7ee3be208/download/precios_2026.csv"
UY_PRODUCTS = "https://catalogodatos.gub.uy/dataset/c2edcd30-8a99-45da-b208-b76056de430e/resource/03e4e104-5a4a-4597-988f-7ba6df749ff8/download/productos.csv"
UY_STORES = "https://catalogodatos.gub.uy/dataset/c2edcd30-8a99-45da-b208-b76056de430e/resource/26a1743a-2a63-4712-a220-a5a19879e748/download/establecimiento.csv"

GR_URL = "https://warply.s3.amazonaws.com/applications/ed840ad545884deeb6c6b699176797ed/basket-retailers/prices.json"


def session() -> requests.Session:
    s = requests.Session()
    s.trust_env = False
    s.headers.update(H)
    return s


def done(path: Path) -> bool:
    return path.with_name(path.name + ".ok").exists()


def mark(path: Path) -> None:
    path.with_name(path.name + ".ok").write_text(utc_now(), encoding="utf-8")


def blank() -> dict:
    return {k: "" for k in NORM_FIELDS}


def num(value: str) -> str:
    value = (value or "").strip()
    if value in {"\\N", r"\N"}:
        return ""
    if value in {"", "NA", "NULL", "None", "nan"}:
        return ""
    if "," in value and "." not in value:
        value = value.replace(",", ".")
    return value


def retry(label: str, fn, attempts: int = 5):
    delay = 5
    last = None
    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except Exception as exc:
            last = exc
            log_status("retry", {"label": label, "attempt": attempt, "error": str(exc)[:220]})
            time.sleep(delay)
            delay = min(delay * 2, 45)
    raise last


def download_file(s: requests.Session, url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)

    def once():
        with s.get(url, timeout=600, stream=True) as resp:
            resp.raise_for_status()
            with dest.open("wb") as fh:
                for chunk in resp.iter_content(1024 * 1024):
                    if chunk:
                        fh.write(chunk)
        head = dest.read_bytes()[:300]
        if head.lstrip().lower().startswith(b"<html") or b"Access Denied" in head:
            dest.unlink(missing_ok=True)
            raise RuntimeError(f"blocked: {url}")

    retry(url.rsplit("/", 1)[-1][:80], once)


def download_resume(s: requests.Session, url: str, dest: Path, chunk: int = 8 * 1024 * 1024) -> None:
    """Resume a large file in Range chunks. Connections here die around 20MB."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    total = None
    for _ in range(8):
        try:
            probe = s.get(url, headers={"Range": "bytes=0-0"}, timeout=60)
            if probe.status_code == 206 and probe.headers.get("content-range"):
                total = int(probe.headers["content-range"].rsplit("/", 1)[-1])
            elif probe.status_code == 200 and probe.headers.get("content-length"):
                total = int(probe.headers["content-length"])
            probe.close()
            if total:
                break
        except Exception as exc:
            log_status("uy_probe", {"error": str(exc)[:160]})
            time.sleep(3)
    if not total:
        raise RuntimeError("could not learn Uruguay file size")
    while dest.stat().st_size < total if dest.exists() else True:
        start = dest.stat().st_size if dest.exists() else 0
        if start >= total:
            break
        end = min(start + chunk - 1, total - 1)
        got = False
        for attempt in range(1, 40):
            try:
                with s.get(
                    url,
                    headers={"Range": f"bytes={start}-{end}"},
                    timeout=180,
                    stream=True,
                ) as resp:
                    if resp.status_code != 206:
                        raise RuntimeError(f"range status {resp.status_code}")
                    with dest.open("ab") as fh:
                        for piece in resp.iter_content(256 * 1024):
                            if piece:
                                fh.write(piece)
                if dest.stat().st_size <= start:
                    raise RuntimeError("range wrote nothing")
                got = True
                break
            except Exception as exc:
                if dest.exists() and dest.stat().st_size > start:
                    with dest.open("r+b") as fh:
                        fh.truncate(start)
                log_status(
                    "uy_chunk",
                    {"start": start, "attempt": attempt, "error": str(exc)[:160]},
                )
                time.sleep(min(5 * attempt, 30))
        if not got:
            raise RuntimeError(f"chunk failed at {start}")
        log_status("uy_bytes", {"have": dest.stat().st_size, "total": total})


def load_bytes(s: requests.Session, url: str) -> bytes:
    def once():
        r = s.get(url, timeout=120)
        r.raise_for_status()
        if r.content[:20].lstrip().lower().startswith(b"<html") or b"Access Denied" in r.content[:400]:
            raise RuntimeError(f"blocked: {url}")
        return r.content

    return retry(url.rsplit("/", 1)[-1][:80], once, attempts=25)


def read_table(raw: bytes, delimiter: str) -> list[dict]:
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            text = raw.decode(encoding)
        except UnicodeDecodeError:
            continue
        rows = list(csv.DictReader(io.StringIO(text), delimiter=delimiter))
        if rows or text.strip():
            return rows
    return []


def collect_uy(s: requests.Session) -> None:
    dest = DATA / "UY" / "prices_2026.csv.gz"
    if done(dest):
        log_status("uy_skip", {"path": str(dest)})
        return
    products = {
        (row.get("id.producto") or "").strip(): row
        for row in read_table(load_bytes(s, UY_PRODUCTS), ";")
    }
    stores = {
        (row.get("id.establecimientos") or "").strip(): row
        for row in read_table(load_bytes(s, UY_STORES), ";")
    }
    log_status("uy_lookup", {"products": len(products), "stores": len(stores)})
    writer = GzipCsv(dest, NORM_FIELDS)
    promo_rows = 0
    raw_path = Path(r"E:\grocery-tmp\uy_precios_2026.csv")
    try:
        download_resume(s, UY_PRICES, raw_path)
        with raw_path.open("r", encoding="utf-8", newline="") as text:
            for row in csv.DictReader(text):
                offer = (row.get("Oferta") or "").strip()
                price = num(row.get("Precio") or "")
                product = products.get((row.get("Presentacion_Producto") or "").strip(), {})
                store = stores.get((row.get("Establecimiento") or "").strip(), {})
                out = blank()
                out.update(
                    {
                        "country": "UY",
                        "currency": "UYU",
                        "chain": store.get("cadena") or "",
                        "store_id": (row.get("Establecimiento") or "").strip(),
                        "store_name": store.get("nombre.sucursal") or "",
                        "region": " / ".join(
                            p for p in (store.get("depto") or "", store.get("ciudad") or "") if p
                        ),
                        "product": product.get("nombre") or product.get("producto") or "",
                        "brand": product.get("marca") or "",
                        "category": product.get("producto") or "",
                        "unit": product.get("especificacion") or "",
                        "regular_price": "" if offer == "1" else price,
                        "promo_price": price if offer == "1" else "",
                        "valid_from": (row.get("Fecha") or "")[:10],
                        "price_kind": "promo" if offer == "1" else "shelf",
                        "source": "gub.uy-sipc",
                        "source_url": UY_PRICES,
                    }
                )
                writer.write(out)
                if offer == "1":
                    promo_rows += 1
                if writer.rows % 500000 == 0:
                    log_status("uy_progress", {"rows": writer.rows, "promo_rows": promo_rows})
    except Exception:
        writer.abort()
        raise
    writer.close()
    mark(dest)
    raw_path.unlink(missing_ok=True)
    log_status("uy_done", {"rows": writer.rows, "promo_rows": promo_rows, "path": str(dest)})


def collect_cl(s: requests.Session) -> None:
    raw_path = Path(r"E:\grocery-tmp\cl_year.csv")
    failed = []
    for url in CL_URLS:
        year = url.rsplit("_", 1)[-1].replace(".csv", "")
        dest = DATA / "CL" / f"supermarket_{year}.csv.gz"
        if done(dest):
            log_status("cl_skip", {"year": year})
            continue
        writer = GzipCsv(dest, NORM_FIELDS)
        try:
            download_file(s, url, raw_path)
            with raw_path.open("r", encoding="utf-8-sig", newline="") as text:
                for row in csv.DictReader(text):
                    kind = (row.get("Tipo de punto monitoreo") or "").strip().casefold()
                    if kind not in SUPER_TYPES:
                        continue
                    out = blank()
                    out.update(
                        {
                            "country": "CL",
                            "currency": "CLP",
                            "chain": row.get("Tipo de punto monitoreo") or "",
                            "store_name": row.get("Sector") or "",
                            "region": row.get("Region") or "",
                            "product": row.get("Producto") or "",
                            "category": row.get("Grupo") or "",
                            "unit": row.get("Unidad") or "",
                            "regular_price": num(row.get("Precio promedio") or ""),
                            "price_min": num(row.get("Precio minimo") or ""),
                            "price_max": num(row.get("Precio maximo") or ""),
                            "valid_from": row.get("Fecha inicio") or "",
                            "valid_to": row.get("Fecha termino") or "",
                            "promo_text": f"week {row.get('Semana') or ''}",
                            "price_kind": "weekly_observed",
                            "source": "odepa-precios-consumidor",
                            "source_url": url,
                        }
                    )
                    writer.write(out)
        except Exception as exc:
            writer.abort()
            failed.append(year)
            log_status("cl_year_fail", {"year": year, "error": str(exc)[:220]})
            continue
        finally:
            raw_path.unlink(missing_ok=True)
        writer.close()
        mark(dest)
        log_status("cl_year", {"year": year, "rows": writer.rows})
    if failed:
        raise RuntimeError("chile years failed: " + ",".join(failed))


def collect_bg(s: requests.Session) -> None:
    dest = DATA / "BG" / "chain_prices.csv.gz"
    if done(dest):
        log_status("bg_skip", {"path": str(dest)})
        return
    page = s.get("https://kolkostruva.bg/opendata", timeout=60)
    page.raise_for_status()
    links = []
    for part in page.text.split('href="')[1:]:
        href = part.split('"', 1)[0]
        if "/opendata_files/" in href and href.endswith(".zip"):
            if href.startswith("/"):
                href = "https://kolkostruva.bg" + href
            links.append(href)
    links = sorted(set(links))
    log_status("bg_zips", {"n": len(links)})
    writer = GzipCsv(dest, NORM_FIELDS)
    try:
        for url in links:
            day = url.rsplit("/", 1)[-1].replace(".zip", "")
            raw = load_bytes(s, url)
            with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                for name in zf.namelist():
                    if not name.lower().endswith(".csv"):
                        continue
                    chain = Path(name).name.split("_")[0].split(" (")[0].strip()
                    rows = read_table(zf.read(name), ",")
                    for row in rows:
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
            log_status("bg_day", {"day": day, "rows": writer.rows})
    except Exception:
        writer.abort()
        raise
    writer.close()
    mark(dest)
    log_status("bg_done", {"rows": writer.rows, "path": str(dest)})


def _rs_datasets(s: requests.Session) -> list[dict]:
    found = []
    seen = set()
    for query in ("cenovnik", "cenovnici"):
        page = 1
        while page < 20:
            payload = s.get(
                "https://data.gov.rs/api/1/datasets/",
                params={"q": query, "page_size": 50, "page": page},
                timeout=60,
            ).json()
            batch = payload.get("data") or []
            if not batch:
                break
            for item in batch:
                if item.get("id") in seen:
                    continue
                seen.add(item.get("id"))
                found.append(item)
            if not payload.get("next_page"):
                break
            page += 1
    return found


def collect_rs(s: requests.Session) -> None:
    dest = DATA / "RS" / "price_lists.csv.gz"
    if done(dest):
        log_status("rs_skip", {"path": str(dest)})
        return
    datasets = _rs_datasets(s)
    log_status("rs_datasets", {"n": len(datasets)})
    writer = GzipCsv(dest, NORM_FIELDS)
    files = 0
    try:
        for item in datasets:
            for res in item.get("resources") or []:
                url = res.get("url") or ""
                fmt = (res.get("format") or "").lower()
                if not url or fmt not in {"csv", "file", "txt"} and not url.lower().endswith(".csv"):
                    if not url.lower().endswith(".csv"):
                        continue
                try:
                    raw = load_bytes(s, url)
                except Exception as exc:
                    log_status("rs_file_skip", {"file": url[-120:], "error": str(exc)[:200]})
                    continue
                table = read_table(raw, ";")
                if not table or "Barkod proizvoda" not in table[0]:
                    log_status("rs_file_skip", {"file": url[-120:], "error": "not a retail barcode price list"})
                    continue
                files += 1
                for row in table:
                    regular = num(row.get("Redovna cena") or "")
                    promo = num(row.get("Snižena cena") or row.get("Snizena cena") or "")
                    out = blank()
                    out.update(
                        {
                            "country": "RS",
                            "currency": "RSD",
                            "chain": row.get("Naziv trgovca – formata")
                            or row.get("Naziv trgovca - formata")
                            or item.get("title")
                            or "",
                            "barcode": row.get("Barkod proizvoda") or "",
                            "product": row.get("Naziv proizvoda") or "",
                            "brand": row.get("Robna marka") or "",
                            "category": row.get("NAZIV KATEGORIJE") or "",
                            "unit": row.get("Jedinica mere") or "",
                            "regular_price": regular,
                            "promo_price": promo,
                            "valid_from": row.get("Datum početka sniženja") or row.get("Datum cenovnika") or "",
                            "valid_to": row.get("Datum kraja sniženja") or "",
                            "price_kind": "promo" if promo else "shelf",
                            "source": "data.gov.rs-cenovnik",
                            "source_url": url,
                        }
                    )
                    writer.write(out)
                log_status("rs_file", {"file": url.rsplit("/", 1)[-1], "rows": writer.rows})
    except Exception:
        writer.abort()
        raise
    writer.close()
    mark(dest)
    log_status("rs_done", {"files": files, "rows": writer.rows, "path": str(dest)})


def _category_names(nodes, acc=None) -> dict:
    acc = acc or {}
    for node in nodes or []:
        if isinstance(node, dict):
            if "uuid" in node and "name" in node:
                acc[node["uuid"]] = node["name"]
            _category_names(node.get("sub_categories") or [], acc)
    return acc


def collect_gr(s: requests.Session) -> None:
    dest = DATA / "GR" / "e_katanalotis.csv.gz"
    if done(dest):
        log_status("gr_skip", {"path": str(dest)})
        return
    payload = s.get(GR_URL, headers={"Referer": "https://e-katanalotis.gov.gr/"}, timeout=90).json()
    result = payload["context"]["MAPP_PRODUCTS"]["result"]
    merchants = {}
    for merchant in result.get("merchants") or []:
        merchants[int(merchant["merchant_uuid"])] = merchant.get("display_name") or merchant.get("name")
    suppliers = {row.get("id"): row.get("name") for row in result.get("suppliers") or []}
    categories = _category_names(result.get("categories") or [])
    writer = GzipCsv(dest, NORM_FIELDS)
    try:
        for product in result.get("products") or []:
            extra = {}
            if product.get("extra_fields"):
                try:
                    extra = json.loads(product["extra_fields"])
                except json.JSONDecodeError:
                    extra = {}
            cats = product.get("category") or []
            category = categories.get(cats[0], "") if cats else ""
            kind = "promo" if product.get("promo") else "shelf"
            for price in product.get("prices") or []:
                merchant_id = int(price.get("merchant_uuid"))
                out = blank()
                out.update(
                    {
                        "country": "GR",
                        "currency": "EUR",
                        "chain": merchants.get(merchant_id, str(merchant_id)),
                        "barcode": str(product.get("barcode") or ""),
                        "product": product.get("name") or "",
                        "brand": suppliers.get(product.get("supplier"), "") or "",
                        "category": category,
                        "unit": extra.get("unit") or (str(product.get("quantity") or "")),
                        "regular_price": "" if kind == "promo" else num(str(price.get("price") or "")),
                        "promo_price": num(str(price.get("price") or "")) if kind == "promo" else "",
                        "valid_from": extra.get("date") or "",
                        "price_kind": kind,
                        "source": "e-katanalotis",
                        "source_url": GR_URL,
                    }
                )
                writer.write(out)
    except Exception:
        writer.abort()
        raise
    writer.close()
    mark(dest)
    log_status("gr_done", {"rows": writer.rows, "path": str(dest)})


def note_blocked(s: requests.Session) -> None:
    checks = {
        "AR": "https://datos.produccion.gob.ar/api/3/action/package_show?id=sepa-precios",
        "MX": "https://repodatos.atdt.gob.mx/api_update/profeco/programa_quien_es_quien_precios_2026/b07_2026_q1.csv",
        "GR_posokanei": "https://api.posokanei.gov.gr/meta/stats",
    }
    blocked = []
    for code, url in checks.items():
        try:
            r = s.get(url, timeout=30)
            if r.status_code != 200 or b"Access Denied" in r.content[:500] or b"403" in r.content[:80]:
                blocked.append({"country": code, "status": r.status_code, "url": url})
        except Exception as exc:
            blocked.append({"country": code, "error": str(exc)[:200], "url": url})
    (DATA / "blocked.json").write_text(json.dumps(blocked, ensure_ascii=False, indent=2), encoding="utf-8")
    log_status("blocked", {"n": len(blocked)})


def main() -> None:
    s = session()
    note_blocked(s)
    for fn in (collect_gr, collect_rs, collect_bg, collect_cl, collect_uy):
        try:
            fn(s)
        except Exception as exc:
            log_status(fn.__name__ + "_fail", {"error": str(exc)[:400]})


if __name__ == "__main__":
    main()
