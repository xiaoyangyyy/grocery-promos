"""Czech average consumer prices from the statistical office open data."""

import csv
import io
import re

import requests

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

SETS = ["CEN0101D", "CEN0101N", "CEN0101", "CEN0101R", "CEN0102"]
MONTHS = {
    "leden": "01",
    "únor": "02",
    "unor": "02",
    "březen": "03",
    "brezen": "03",
    "duben": "04",
    "květen": "05",
    "kveten": "05",
    "červen": "06",
    "cerven": "06",
    "červenec": "07",
    "cervenec": "07",
    "srpen": "08",
    "září": "09",
    "zari": "09",
    "říjen": "10",
    "rijen": "10",
    "listopad": "11",
    "prosinec": "12",
}


def _when(row: dict) -> str:
    code = (row.get("CasM") or "").strip()
    if re.match(r"\d{4}-\d{2}", code):
        return code[:7]
    text = (row.get("Měsíce") or "").strip().lower()
    parts = text.split()
    if len(parts) == 2 and parts[1].isdigit() and parts[0] in MONTHS:
        return f"{parts[1]}-{MONTHS[parts[0]]}"
    return code or text


def _unit(product: str) -> tuple[str, str]:
    match = re.search(r"\[(.+)]\s*$", product)
    if not match:
        return product, ""
    return product[: match.start()].strip(), match.group(1).strip()


def _fetch(s: requests.Session, code: str) -> str:
    url = f"https://data.csu.gov.cz/opendata/sady/{code}/distribuce/csv"
    resp = s.get(url, timeout=60)
    if resp.status_code != 200 or not resp.content.startswith(b'"') and b"Ukazatel" not in resp.content[:200]:
        url = f"https://data.csu.gov.cz/api/dotaz/v1/data/sady/{code}?format=CSV"
        resp = s.get(url, timeout=90)
    resp.raise_for_status()
    if b"Ukazatel" not in resp.content[:400]:
        raise RuntimeError(f"{code} is not a price table")
    return resp.content.decode("utf-8-sig"), url


def collect_cz(s: requests.Session) -> None:
    dest = DATA / "CZ" / "average_prices.csv.gz"
    if done(dest):
        log_status("cz_skip", {"path": str(dest)})
        return
    writer = GzipCsv(dest, NORM_FIELDS)
    used = 0
    try:
        for code in SETS:
            try:
                text, url = _fetch(s, code)
            except Exception as exc:
                log_status("cz_set_skip", {"set": code, "error": str(exc)[:160]})
                continue
            used += 1
            for row in csv.DictReader(io.StringIO(text)):
                price = (row.get("Hodnota") or "").strip()
                product = (row.get("Druh zboží") or "").strip()
                if not price or not product:
                    continue
                name, unit = _unit(product)
                out = blank()
                out.update(
                    {
                        "country": "CZ",
                        "currency": "CZK",
                        "chain": "ČSÚ",
                        "region": (row.get("Území") or "").strip(),
                        "barcode": (row.get("CENREP4") or "").strip(),
                        "product": name,
                        "unit": unit,
                        "regular_price": price,
                        "valid_from": _when(row),
                        "price_kind": "weekly_observed",
                        "source": "csu",
                        "source_url": url,
                    }
                )
                writer.write(out)
            log_status("cz_set", {"set": code, "rows": writer.rows})
    except Exception:
        writer.abort()
        raise
    if not used:
        writer.abort()
        raise RuntimeError("no Czech price files")
    writer.close()
    mark(dest)
    log_status("cz_done", {"rows": writer.rows, "path": str(dest)})


def main() -> None:
    collect_cz(session())


if __name__ == "__main__":
    main()
