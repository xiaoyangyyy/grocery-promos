"""Norway monthly pump prices for gasoline and diesel.

Statistics Norway table 09654 is kroner per litre, not a price index.
"""

from __future__ import annotations

import csv
import io

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

URL = "https://data.ssb.no/api/v0/en/table/09654"
QUERY = {
    "query": [
        {"code": "PetroleumProd", "selection": {"filter": "all", "values": ["*"]}},
        {"code": "ContentsCode", "selection": {"filter": "all", "values": ["*"]}},
        {"code": "Tid", "selection": {"filter": "all", "values": ["*"]}},
    ],
    "response": {"format": "csv"},
}


def month_of(label: str) -> str:
    text = label.strip().strip('"')
    if len(text) == 7 and text[4] == "M" and text[:4].isdigit():
        return f"{text[:4]}-{text[5:]}-01"
    return ""


def price_str(value: str) -> str:
    text = value.strip().strip('"').replace(",", ".")
    if text in {"", ".", "..", "..."}:
        return ""
    try:
        number = float(text)
    except ValueError:
        return ""
    if number <= 0:
        return ""
    return f"{number:.4f}".rstrip("0").rstrip(".")


def main() -> None:
    dest = DATA / "NO" / "fuel_prices.csv.gz"
    if done(dest):
        log_status("no_skip", {"path": str(dest)})
        return
    http = session()
    response = http.post(URL, json=QUERY, timeout=60)
    response.raise_for_status()
    text = response.content.decode("utf-8-sig")
    if not text.lower().startswith("petroleum") and ";" not in text[:80] and "," not in text[:80]:
        raise RuntimeError(text[:200])
    sample = text.splitlines()[0]
    delimiter = ";" if sample.count(";") >= sample.count(",") else ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    header = next(reader)
    out = GzipCsv(dest, NORM_FIELDS)
    try:
        for row in reader:
            product = row[0].strip().strip('"')
            if not product:
                continue
            for label, value in zip(header[1:], row[1:]):
                updated = month_of(label.strip().strip('"').split()[-1])
                amount = price_str(value)
                if not amount or not updated:
                    continue
                item = blank()
                item.update(
                    {
                        "country": "NO",
                        "currency": "NOK",
                        "chain": "Statistics Norway",
                        "region": "Norway",
                        "product": product,
                        "unit": "1 litre",
                        "regular_price": amount,
                        "valid_from": updated,
                        "price_kind": "weekly_observed",
                        "source": "ssb",
                        "source_url": URL,
                    }
                )
                out.write(item)
        if out.rows == 0:
            raise RuntimeError(text[:300])
        out.close()
        mark(dest)
        log_status("no_done", {"rows": out.rows})
    except Exception:
        out.abort()
        raise


if __name__ == "__main__":
    main()
