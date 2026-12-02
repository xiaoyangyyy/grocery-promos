"""Peru INDECOPI store prices from the public workbook."""

from __future__ import annotations

import openpyxl
import requests

from collect_open import blank, done, mark, num
from common import DATA, GzipCsv, NORM_FIELDS, log_status

URL = (
    "https://www.datosabiertos.gob.pe/sites/default/files/"
    "INDECOPI%20-%20Monitoreo%20de%20precios%20canasta%20b%C3%A1sica_0.xlsx"
)
MONTHS = {
    "ENERO": "01",
    "FEBRERO": "02",
    "MARZO": "03",
    "ABRIL": "04",
    "MAYO": "05",
    "JUNIO": "06",
    "JULIO": "07",
    "AGOSTO": "08",
    "SETIEMBRE": "09",
    "SEPTIEMBRE": "09",
    "OCTUBRE": "10",
    "NOVIEMBRE": "11",
    "DICIEMBRE": "12",
}


def collect_pe(s: requests.Session) -> None:
    dest = DATA / "PE" / "basket_prices.csv.gz"
    if done(dest):
        log_status("pe_skip", {"path": str(dest)})
        return
    raw = s.get(URL, timeout=60)
    raw.raise_for_status()
    path = DATA / "PE" / "_src.xlsx"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw.content)
    book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    sheet = book[book.sheetnames[0]]
    rows = sheet.iter_rows(values_only=True)
    header = [str(cell or "").strip() for cell in next(rows)]
    index = {name: i for i, name in enumerate(header)}
    writer = GzipCsv(dest, NORM_FIELDS)
    try:
        for row in rows:
            if not row or not row[index["PRODUCTO"]]:
                continue
            year = str(row[index["AÑO"]] or "").strip()
            month = MONTHS.get(str(row[index["MES"]] or "").strip().upper(), "")
            when = f"{year}-{month}" if year and month else year
            cell = row[index["PRECIO (S/)"]]
            price = num("" if cell is None else str(cell))
            if not price:
                continue
            region = " / ".join(
                str(row[index[key]] or "").strip()
                for key in ("REGIÓN", "PROVINCIA", "DISTRITO")
                if str(row[index[key]] or "").strip()
            )
            out = blank()
            out.update(
                {
                    "country": "PE",
                    "currency": "PEN",
                    "chain": str(row[index["DIRECCIÓN DEL LOCAL"]] or "").strip(),
                    "store_name": str(row[index["DIRECCIÓN DEL LOCAL"]] or "").strip(),
                    "region": region,
                    "product": str(row[index["PRODUCTO"]] or "").strip(),
                    "brand": str(row[index["MARCA"]] or "").strip(),
                    "unit": str(row[index["PRESENTACIÓN"]] or "").strip(),
                    "regular_price": price,
                    "valid_from": when,
                    "price_kind": "shelf",
                    "source": "indecopi",
                    "source_url": URL,
                }
            )
            writer.write(out)
    except Exception:
        writer.abort()
        raise
    writer.close()
    book.close()
    path.unlink(missing_ok=True)
    mark(dest)
    log_status("pe_done", {"rows": writer.rows, "path": str(dest)})


def main() -> None:
    from collect_open import session

    collect_pe(session())


if __name__ == "__main__":
    main()
