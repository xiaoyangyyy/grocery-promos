"""Brazil ANP station prices for automotive fuel and 13 kg LPG.

Semester files published by the agency. Monthly copies of the same survey
are not downloaded again. Valor de Compra is the distributor price and is
not saved.
"""

from __future__ import annotations

import csv
import io
import re
import shutil
import subprocess
import time
import zipfile
from pathlib import Path

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

PAGE = "https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/serie-historica-de-precos-de-combustiveis"
TMP = Path(r"E:\grocery-tmp")


def price_str(value: str) -> str:
    text = (value or "").strip().replace(" ", "")
    if text in {"", "-", ".", ".."}:
        return ""
    if "," in text:
        text = text.replace(".", "").replace(",", ".")
    try:
        number = float(text)
    except ValueError:
        return ""
    if number <= 0:
        return ""
    return f"{number:.4f}".rstrip("0").rstrip(".")


def day_of(value: str) -> str:
    match = re.match(r"(\d{2})/(\d{2})/(\d{4})", (value or "").strip())
    if not match:
        return ""
    day, month, year = match.groups()
    return f"{year}-{month}-{day}"


def unit_of(value: str) -> str:
    low = (value or "").lower()
    if "13" in low and "kg" in low:
        return "13 kg"
    if "litro" in low or "/ l" in low:
        return "1 litre"
    return " ".join((value or "").split())


def decode(content: bytes) -> str:
    if content.startswith(b"\xef\xbb\xbf"):
        return content.decode("utf-8-sig")
    try:
        return content.decode("utf-8")
    except UnicodeDecodeError:
        return content.decode("latin-1")


def records(text: str):
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    header = None
    for line in text.split("\n"):
        if not line.strip():
            continue
        try:
            fields = next(csv.reader([line], delimiter=";"))
        except csv.Error:
            continue
        if header is None:
            joined = ";".join(fields).lower()
            if "produto" not in joined or "venda" not in joined:
                continue
            header = [name.strip() for name in fields]
            continue
        if len(fields) != len(header):
            continue
        yield dict(zip(header, fields))


def write_text(text: str, dest: Path, source_url: str) -> int:
    reader = records(text)
    fields = None
    first = next(reader, None)
    if first:
        fields = {name.strip(): name for name in first}
    fields = fields or {}

    def col(*options: str) -> str:
        for option in options:
            for key, original in fields.items():
                if option in key.lower():
                    return original
        return ""

    product_col = col("produto")
    price_col = col("valor de venda")
    date_col = col("data da coleta")
    unit_col = col("unidade")
    chain_col = col("bandeira")
    store_col = col("revenda")
    id_col = col("cnpj")
    city_col = col("municipio", "município")
    state_col = col("estado")
    if not product_col or not price_col or not date_col:
        raise RuntimeError("unexpected ANP header: " + ",".join(fields))
    out = GzipCsv(dest, NORM_FIELDS)
    try:
        for row in reader:
            amount = price_str(row.get(price_col) or "")
            product = " ".join((row.get(product_col) or "").split())
            day = day_of(row.get(date_col) or "")
            if not amount or not product or not day:
                continue
            city = " ".join((row.get(city_col) or "").split()) if city_col else ""
            state = " ".join((row.get(state_col) or "").split()) if state_col else ""
            item = blank()
            item.update(
                {
                    "country": "BR",
                    "currency": "BRL",
                    "chain": " ".join((row.get(chain_col) or "ANP").split()) if chain_col else "ANP",
                    "store_id": " ".join((row.get(id_col) or "").split()) if id_col else "",
                    "store_name": " ".join((row.get(store_col) or "").split()) if store_col else "",
                    "region": ", ".join(part for part in (city, state) if part),
                    "product": product,
                    "unit": unit_of(row.get(unit_col) or "") if unit_col else "",
                    "regular_price": amount,
                    "valid_from": day,
                    "price_kind": "shelf",
                    "source": "anp",
                    "source_url": source_url,
                }
            )
            out.write(item)
        if first:
            amount = price_str(first.get(price_col) or "")
            product = " ".join((first.get(product_col) or "").split())
            day = day_of(first.get(date_col) or "")
            if amount and product and day:
                city = " ".join((first.get(city_col) or "").split()) if city_col else ""
                state = " ".join((first.get(state_col) or "").split()) if state_col else ""
                item = blank()
                item.update(
                    {
                        "country": "BR",
                        "currency": "BRL",
                        "chain": " ".join((first.get(chain_col) or "ANP").split()) if chain_col else "ANP",
                        "store_id": " ".join((first.get(id_col) or "").split()) if id_col else "",
                        "store_name": " ".join((first.get(store_col) or "").split()) if store_col else "",
                        "region": ", ".join(part for part in (city, state) if part),
                        "product": product,
                        "unit": unit_of(first.get(unit_col) or "") if unit_col else "",
                        "regular_price": amount,
                        "valid_from": day,
                        "price_kind": "shelf",
                        "source": "anp",
                        "source_url": source_url,
                    }
                )
                out.write(item)
        if out.rows == 0:
            raise RuntimeError(f"no rows in {dest.name}")
        out.close()
    except Exception:
        out.abort()
        raise
    return out.rows


def links(http) -> list[str]:
    page = http.get(PAGE, timeout=60)
    page.raise_for_status()
    found = []
    for href in sorted(set(re.findall(r'href="([^"]+)"', page.text))):
        if "/shpc/dsas/" not in href:
            continue
        if not href.endswith((".csv", ".zip")):
            continue
        if "precos-semestrais-ca.zip" in href:
            continue
        found.append(href)
    return found


def fetch(url: str, dest: Path) -> bool:
    dest.unlink(missing_ok=True)
    for _ in range(3):
        result = subprocess.run(
            [
                "curl.exe",
                "-L",
                "--fail",
                "--retry",
                "3",
                "--retry-delay",
                "2",
                "-A",
                "Mozilla/5.0",
                "--max-time",
                "240",
                "-o",
                str(dest),
                url,
            ],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0 and dest.exists() and dest.stat().st_size > 1000:
            return True
        dest.unlink(missing_ok=True)
        time.sleep(2)
    return False


def main() -> None:
    http = session()
    urls = links(http)
    log_status("br_anp_files", {"files": len(urls)})
    TMP.mkdir(parents=True, exist_ok=True)
    for url in urls:
        if shutil.disk_usage("D:\\").free < 250 * 1024 * 1024:
            log_status("br_anp_disk", {"free": shutil.disk_usage("D:\\").free})
            break
        stem = url.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        dest = DATA / "BR" / f"anp_{stem}.csv.gz"
        if done(dest):
            continue
        raw_path = TMP / f"{stem}.download"
        if not fetch(url, raw_path):
            log_status("br_anp_skip", {"file": stem})
            continue
        try:
            content = raw_path.read_bytes()
            if content.startswith(b"PK"):
                with zipfile.ZipFile(io.BytesIO(content)) as archive:
                    names = [name for name in archive.namelist() if name.lower().endswith(".csv")]
                    if not names:
                        raise RuntimeError(f"{stem} has no csv")
                    text = "\n".join(decode(archive.read(name)) for name in names)
            else:
                text = decode(content)
            rows = write_text(text, dest, url)
            mark(dest)
            log_status("br_anp_done", {"file": stem, "rows": rows})
        except Exception as exc:
            log_status("br_anp_fail", {"file": stem, "error": type(exc).__name__, "detail": str(exc)[:180]})
        finally:
            raw_path.unlink(missing_ok=True)
        time.sleep(0.8)


if __name__ == "__main__":
    main()
