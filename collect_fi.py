"""Finland StatFin average prices.

Table 011: commodity averages, monthly, 2002-2018.
Table 11xx: liquid-fuel averages, monthly, 2002-2026.
CPI index tables are not saved. The annual-average column is skipped.
"""

from __future__ import annotations

import re

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, log_status

TABLES = [
    (
        "commodity_prices.csv.gz",
        "https://statfin.stat.fi/PxWeb/Resources/PX/Databases/StatFin_Passiivi/khi/statfinpas_khi_pxt_011_201812.px",
        "windows-1252",
        "011",
    ),
    (
        "fuel_prices.csv.gz",
        "https://pxdata.stat.fi/PxWeb/Resources/PX/Databases/StatFin/khi/11xx.px",
        "utf-8-sig",
        "11xx",
    ),
]

MONTHS = {
    "January": "01",
    "February": "02",
    "March": "03",
    "April": "04",
    "May": "05",
    "June": "06",
    "July": "07",
    "August": "08",
    "September": "09",
    "October": "10",
    "November": "11",
    "December": "12",
}


def assignment(text: str, key: str) -> str:
    start = text.find(key + "=")
    if start < 0:
        return ""
    index = start + len(key) + 1
    chars = []
    quoted = False
    while index < len(text):
        char = text[index]
        if char == '"':
            if quoted and index + 1 < len(text) and text[index + 1] == '"':
                chars.append('"')
                index += 2
                continue
            quoted = not quoted
        if char == ";" and not quoted:
            break
        chars.append(char)
        index += 1
    return "".join(chars)


def quoted(body: str) -> list[str]:
    return [item.replace('""', '"') for item in re.findall(r'"((?:[^"]|"")*)"', body)]


def values_for(text: str, name: str) -> list[str]:
    body = assignment(text, f'VALUES[en]("{name}")') or assignment(text, f'VALUES("{name}")')
    return quoted(body)


def codes_for(text: str, name: str) -> list[str]:
    body = assignment(text, f'CODES[en]("{name}")') or assignment(text, f'CODES("{name}")')
    return quoted(body) if body else []


def split_unit(name: str) -> tuple[str, str]:
    if "," not in name:
        return name, ""
    product, unit = name.rsplit(",", 1)
    unit = unit.strip()
    if re.search(r"\d", unit):
        return product.strip(), unit
    return name, ""


def valid_from(point: dict) -> str:
    month = point.get("Month", "")
    year = point.get("Year", "")
    matched = re.fullmatch(r"(\d{4})M(\d{2})", month)
    if matched:
        return f"{matched.group(1)}-{matched.group(2)}-01"
    if month in MONTHS and year.isdigit():
        return f"{year}-{MONTHS[month]}-01"
    return ""


def collect_table(text: str, table_id: str, url: str, dest) -> int:
    stub = quoted(assignment(text, "STUB[en]"))
    heading = quoted(assignment(text, "HEADING[en]"))
    if not stub:
        raise RuntimeError(f"{table_id} has no English stub")
    values = {name: values_for(text, name) for name in stub + heading}
    codes = {name: codes_for(text, name) for name in stub + heading}
    tokens = text[text.find("DATA=") + 5 :].split()
    order = list(reversed(heading)) + list(reversed(stub))
    expected = 1
    for name in order:
        expected *= len(values[name])
    if expected != len(tokens):
        raise RuntimeError(f"{table_id} values {len(tokens)} != {expected}")
    out = GzipCsv(dest, blank().keys())
    try:
        for index, token in enumerate(tokens):
            if token in {".", "..", "...", "....", '"."', '".."'} :
                continue
            try:
                price = f"{float(token):.4f}".rstrip("0").rstrip(".")
            except ValueError:
                continue
            point = {}
            cursor = index
            for name in order:
                choices = values[name]
                point[name] = choices[cursor % len(choices)]
                cursor //= len(choices)
            start = valid_from(point)
            if not start:
                continue
            commodity = point.get("Commodity", "")
            product, unit = split_unit(commodity)
            code_list = codes.get("Commodity", [])
            commodities = values.get("Commodity", [])
            barcode = ""
            if commodity in commodities:
                position = commodities.index(commodity)
                if position < len(code_list):
                    barcode = code_list[position]
            item = blank()
            item.update(
                {
                    "country": "FI",
                    "currency": "EUR",
                    "chain": "Statistics Finland",
                    "region": "Finland",
                    "barcode": barcode,
                    "product": product,
                    "unit": unit,
                    "regular_price": price,
                    "promo_text": table_id,
                    "valid_from": start,
                    "price_kind": "weekly_observed",
                    "source": "statfin",
                    "source_url": url,
                }
            )
            out.write(item)
        out.close()
    except Exception:
        out.abort()
        raise
    return out.rows


def main() -> None:
    for filename, url, encoding, table_id in TABLES:
        dest = DATA / "FI" / filename
        if done(dest):
            log_status("fi_skip", {"table": table_id})
            continue
        response = session().get(url, timeout=90)
        response.raise_for_status()
        if b"AXIS-VERSION" not in response.content[:400] and b"CHARSET" not in response.content[:200]:
            raise RuntimeError(f"{table_id} is not a px file")
        text = response.content.decode(encoding)
        rows = collect_table(text, table_id, url, dest)
        mark(dest)
        log_status("fi_done", {"table": table_id, "rows": rows})


if __name__ == "__main__":
    main()
