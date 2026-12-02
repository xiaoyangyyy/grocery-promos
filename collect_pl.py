"""Poland monthly retail prices by region from the GUS local data bank."""

from __future__ import annotations

import csv
import json
import time

import requests

from collect_open import blank, done, mark, session
from common import DATA, GzipCsv, NORM_FIELDS, log_status

SUBJECT = "P2917"
BATCH = 250
MONTHS = {
    "styczeń": "01",
    "luty": "02",
    "marzec": "03",
    "kwiecień": "04",
    "maj": "05",
    "czerwiec": "06",
    "lipiec": "07",
    "sierpień": "08",
    "wrzesień": "09",
    "październik": "10",
    "listopad": "11",
    "grudzień": "12",
}


def _get(s: requests.Session, url: str) -> dict:
    last = ""
    for attempt in range(5):
        try:
            resp = s.get(url, timeout=40)
            if resp.status_code == 200:
                return resp.json()
            last = f"status {resp.status_code}"
            if resp.status_code == 500 and "zablokowana" in resp.text:
                raise RuntimeError("blocked")
            if resp.status_code in {404, 500}:
                if attempt >= 1:
                    return {} if resp.status_code == 404 else None
        except Exception as exc:
            last = str(exc)[:160]
        time.sleep(2 + attempt * 2)
    raise RuntimeError(last or url)


def _variables(s: requests.Session) -> list[dict]:
    cache = DATA / "PL" / "variables.json"
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    found = []
    page = 0
    while True:
        url = (
            "https://bdl.stat.gov.pl/api/v1/variables"
            f"?subject-id={SUBJECT}&page-size=100&page={page}&lang=pl"
        )
        data = _get(s, url)
        rows = data.get("results") or []
        found.extend(
            {"id": row["id"], "month": row.get("n1") or "", "product": row.get("n2") or ""}
            for row in rows
        )
        page += 1
        if page >= (data.get("totalRecords") or 0) / 100 or not rows:
            break
        time.sleep(0.2)
    found.sort(key=lambda row: row["id"])
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(found, ensure_ascii=False), encoding="utf-8")
    log_status("pl_variables", {"n": len(found)})
    return found


def _product_unit(name: str) -> tuple[str, str]:
    marker = " - za "
    if marker in name:
        product, unit = name.split(marker, 1)
        return product.strip(), unit.strip()
    return name.strip(), ""


def _done_ids() -> set[str]:
    path = DATA / "PL" / "done_ids.txt"
    if not path.exists():
        return set()
    return {line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()}


def _remember(var_id: int) -> None:
    path = DATA / "PL" / "done_ids.txt"
    with path.open("a", encoding="utf-8") as fh:
        fh.write(f"{var_id}\n")


class _AppendCsv:
    def __init__(self, path):
        self.path = path
        self._fh = gzip_open(path)
        self._writer = csv.DictWriter(self._fh, fieldnames=NORM_FIELDS, extrasaction="ignore")
        self.rows = 0

    def write(self, row: dict) -> None:
        self._writer.writerow(row)
        self.rows += 1

    def close(self) -> None:
        self._fh.close()

    def abort(self) -> None:
        try:
            self._fh.close()
        except Exception:
            pass


def gzip_open(path):
    import gzip

    return gzip.open(path, "at", encoding="utf-8", newline="")


def _writer_for(dest):
    if dest.exists() and dest.stat().st_size > 0:
        return _AppendCsv(dest)
    return GzipCsv(dest, NORM_FIELDS)


def collect_pl(s: requests.Session) -> None:
    variables = _variables(s)
    finished = _done_ids()
    for start in range(0, len(variables), BATCH):
        dest = DATA / "PL" / f"retail_{start:04d}.csv.gz"
        if done(dest):
            continue
        chunk = variables[start : start + BATCH]
        if all(str(item["id"]) in finished for item in chunk):
            mark(dest)
            continue
        writer = _writer_for(dest)
        failed = 0
        streak = 0
        try:
            for index, item in enumerate(chunk):
                if str(item["id"]) in finished:
                    continue
                month = MONTHS.get((item["month"] or "").strip().lower(), "")
                product, unit = _product_unit(item["product"])
                url = (
                    "https://bdl.stat.gov.pl/api/v1/data/by-variable/"
                    f"{item['id']}?unit-level=2&page-size=100"
                )
                try:
                    data = _get(s, url)
                except Exception as exc:
                    failed += 1
                    streak += 1
                    log_status("pl_item_fail", {"id": item["id"], "error": str(exc)[:160]})
                    if "blocked" in str(exc) or streak >= 5:
                        streak = 5
                        break
                    continue
                if not data:
                    failed += 1
                    streak += 1
                    log_status("pl_item_fail", {"id": item["id"], "error": "empty"})
                    if streak >= 5:
                        break
                    continue
                streak = 0
                for area in data.get("results") or []:
                    region = (area.get("name") or "").strip()
                    for point in area.get("values") or []:
                        price = point.get("val")
                        year = str(point.get("year") or "")
                        if price is None or not year:
                            continue
                        out = blank()
                        out.update(
                            {
                                "country": "PL",
                                "currency": "PLN",
                                "chain": "GUS",
                                "region": region,
                                "barcode": str(item["id"]),
                                "product": product,
                                "unit": unit,
                                "regular_price": str(price),
                                "valid_from": f"{year}-{month}" if month else year,
                                "price_kind": "weekly_observed",
                                "source": "bdl",
                                "source_url": url,
                            }
                        )
                        writer.write(out)
                _remember(item["id"])
                finished.add(str(item["id"]))
                time.sleep(1.2)
                if index and index % 40 == 0:
                    time.sleep(12)
                if index and index % 25 == 0:
                    log_status("pl_progress", {"start": start, "done": index, "rows": writer.rows})
        except Exception:
            writer.abort()
            raise
        writer.close()
        if streak >= 5:
            log_status("pl_paused", {"start": start, "rows": writer.rows, "failed": failed})
            return
        mark(dest)
        log_status("pl_batch", {"start": start, "rows": writer.rows, "failed": failed})


def main() -> None:
    collect_pl(session())


if __name__ == "__main__":
    main()
