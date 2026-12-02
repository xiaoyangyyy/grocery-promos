"""Latvia official average retail prices, item by month."""

import csv
import io

import requests

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

URL = "https://data.stat.gov.lv/api/v1/en/OSP_PUB/VEK/PC/PCC/PCC010m"
QUERY = {
    "query": [
        {"code": "GOODS_SERVICES", "selection": {"filter": "all", "values": ["*"]}},
        {"code": "ContentsCode", "selection": {"filter": "all", "values": ["*"]}},
        {"code": "TIME", "selection": {"filter": "all", "values": ["*"]}},
    ],
    "response": {"format": "csv"},
}


def _when(label: str) -> str:
    label = label.strip()
    if len(label) == 7 and label[4] == "M" and label[:4].isdigit() and label[5:].isdigit():
        return f"{label[:4]}-{label[5:]}"
    if len(label) == 4 and label.isdigit():
        return label
    return label


def _product_unit(name: str) -> tuple[str, str]:
    if "," in name:
        product, unit = name.rsplit(",", 1)
        return product.strip(), unit.strip()
    return name.strip(), ""


def collect_lv(s: requests.Session) -> None:
    dest = DATA / "LV" / "retail_prices.csv.gz"
    if done(dest):
        log_status("lv_skip", {"path": str(dest)})
        return
    resp = s.post(URL, json=QUERY, timeout=90)
    resp.raise_for_status()
    raw = resp.content
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1257")
    table = csv.reader(io.StringIO(text))
    header = next(table)
    months = header[1:]
    writer = GzipCsv(dest, NORM_FIELDS)
    try:
        for row in table:
            if not row or not row[0].strip():
                continue
            product, unit = _product_unit(row[0].strip())
            for label, cell in zip(months, row[1:]):
                price = cell.strip().replace(",", ".")
                if not price or price in {".", "..", "...", "-"}:
                    continue
                try:
                    float(price)
                except ValueError:
                    continue
                out = blank()
                out.update(
                    {
                        "country": "LV",
                        "currency": "EUR",
                        "chain": "CSP",
                        "region": "Latvia",
                        "product": product,
                        "unit": unit,
                        "regular_price": price,
                        "valid_from": _when(label),
                        "price_kind": "weekly_observed",
                        "source": "csp",
                        "source_url": URL,
                    }
                )
                writer.write(out)
    except Exception:
        writer.abort()
        raise
    writer.close()
    mark(dest)
    log_status("lv_done", {"rows": writer.rows, "path": str(dest)})


def main() -> None:
    collect_lv(session())


if __name__ == "__main__":
    main()
