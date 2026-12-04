"""Brazil daily wholesale prices of fruit and vegetables at supply centres.

CONAB Prohort publishes the recent daily file as CSV. Prices are in real per unit.
"""

from __future__ import annotations

import csv
import io

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

URL = "https://www.gov.br/conab/pt-br/atuacao/informacoes-agropecuarias/hortigranjeiros-prohort/arquivo-de-dados/precos_diarios_20261201_172729.csv"


def price_str(value: str) -> str:
    text = value.strip().replace(" ", "").replace(",", ".")
    if text in {"", "-", ".", ".."}:
        return ""
    try:
        number = float(text)
    except ValueError:
        return ""
    if number <= 0:
        return ""
    return f"{number:.4f}".rstrip("0").rstrip(".")


def main() -> None:
    dest = DATA / "BR" / "produce_prices.csv.gz"
    if done(dest):
        log_status("br_skip", {})
        return
    http = session()
    response = http.get(URL, timeout=60)
    response.raise_for_status()
    text = response.content.decode("cp1252")
    reader = csv.DictReader(io.StringIO(text), delimiter=";")
    out = GzipCsv(dest, NORM_FIELDS)
    written = 0
    try:
        for row in reader:
            product = (row.get("dsc_produto") or "").strip()
            price = price_str(row.get("preco_diario") or "")
            raw_date = (row.get("data_preco") or "").strip()
            if not product or not price or len(raw_date) < 10:
                continue
            day = raw_date[:10].replace("/", "-")
            item = blank()
            item.update(
                {
                    "country": "BR",
                    "currency": "BRL",
                    "chain": "CONAB",
                    "store_name": (row.get("dsc_ceasa") or "").strip(),
                    "region": (row.get("municipio_ceasa") or "").strip(),
                    "product": product,
                    "unit": (row.get("sig_unidade_medida") or "").strip(),
                    "regular_price": price,
                    "valid_from": day,
                    "price_kind": "weekly_observed",
                    "source": "conab",
                    "source_url": URL,
                }
            )
            out.write(item)
            written += 1
        out.close()
    except Exception:
        out.abort()
        raise
    mark(dest)
    log_status("br_done", {"rows": written})


if __name__ == "__main__":
    main()
