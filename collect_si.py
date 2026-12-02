"""Slovenia SURS average retail prices, monthly, 1997-2017.

The published measure is already labelled in euro. Observation counts are skipped.
"""

from __future__ import annotations

import re

from collect_fi import assignment, codes_for, quoted, values_for
from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, log_status

URL = "https://pxweb.stat.si/SiStatData/Resources/PX/Databases/Data/0411001S.px"


def split_good(label: str) -> tuple[str, str, str]:
    matched = re.match(r"^(\d+)\s+(.+?)\s*\[([^\]]+)\]\s*\**$", label)
    if matched:
        return matched.group(1), matched.group(2).strip(), matched.group(3).strip()
    matched = re.match(r"^(\d+)\s+(.+)$", label)
    if matched:
        return matched.group(1), matched.group(2).strip(), ""
    return "", label, ""


def collect(text: str, dest) -> int:
    stub = quoted(assignment(text, "STUB[en]"))
    heading = quoted(assignment(text, "HEADING[en]"))
    values = {name: values_for(text, name) for name in stub + heading}
    codes = {name: codes_for(text, name) for name in stub + heading}
    tokens = text[text.find("DATA=") + 5 :].split()
    order = list(reversed(heading)) + list(reversed(stub))
    expected = 1
    for name in order:
        expected *= len(values[name])
    if expected != len(tokens):
        raise RuntimeError(f"SI values {len(tokens)} != {expected}")
    goods = values["GOODS AND SERVICES"]
    good_codes = codes.get("GOODS AND SERVICES", [])
    out = GzipCsv(dest, blank().keys())
    category = ""
    try:
        for index, token in enumerate(tokens):
            point = {}
            cursor = index
            for name in order:
                choices = values[name]
                point[name] = choices[cursor % len(choices)]
                cursor //= len(choices)
            if not str(point.get("MEASURES", "")).startswith("Average price"):
                continue
            label = point["GOODS AND SERVICES"]
            position = goods.index(label)
            barcode, product, unit = split_good(label)
            if not unit:
                category = product or label
                continue
            if token in {".", "..", "...", "...."}:
                continue
            try:
                price = f"{float(token):.4f}".rstrip("0").rstrip(".")
            except ValueError:
                continue
            if not barcode and position < len(good_codes):
                barcode = good_codes[position]
            month = point["MONTH"]
            matched = re.fullmatch(r"(\d{4})M(\d{2})", month)
            if not matched:
                continue
            item = blank()
            item.update(
                {
                    "country": "SI",
                    "currency": "EUR",
                    "chain": "SURS",
                    "region": "Slovenia",
                    "barcode": barcode,
                    "product": product,
                    "category": category,
                    "unit": unit,
                    "regular_price": price,
                    "promo_text": "0411001S",
                    "valid_from": f"{matched.group(1)}-{matched.group(2)}-01",
                    "price_kind": "weekly_observed",
                    "source": "surs",
                    "source_url": URL,
                }
            )
            out.write(item)
        out.close()
    except Exception:
        out.abort()
        raise
    return out.rows


def main() -> None:
    dest = DATA / "SI" / "retail_prices.csv.gz"
    if done(dest):
        log_status("si_skip", {})
        return
    response = session().get(URL, timeout=90)
    response.raise_for_status()
    if b"AXIS-VERSION" not in response.content[:400] and b"CHARSET" not in response.content[:80]:
        raise RuntimeError("SI file is not px")
    text = response.content.decode("windows-1250")
    rows = collect(text, dest)
    mark(dest)
    log_status("si_done", {"rows": rows})


if __name__ == "__main__":
    main()
