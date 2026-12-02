"""Latest PromoFull snapshot for every Israeli chain that publishes one.

Portals that answer with a captcha or a hard block are skipped and recorded.
Public transparency usernames (empty password) are the ones the retailers
and the Ministry of Economy publish for these files.
"""

from __future__ import annotations

import json
from decimal import Decimal

import israeli_prices as ilp
from israeli_prices.models import FileType

from common import DATA, GzipCsv, log_status

FIELDS = [
    "chain",
    "chain_he",
    "chain_id",
    "store_id",
    "store_name",
    "city",
    "address",
    "barcode",
    "item_code",
    "product",
    "manufacturer",
    "unit",
    "quantity",
    "promo_id",
    "promo_text",
    "valid_from",
    "valid_to",
    "promo_price",
    "discount_rate",
    "min_qty",
    "reward_type",
    "club_id",
    "remarks",
    "source_file",
    "published_at",
]


def _s(value) -> str:
    if value is None:
        return ""
    if isinstance(value, Decimal):
        return format(value, "f")
    return str(value)


def _barcode(item) -> str:
    gtin = getattr(item, "gtin", None) or ""
    if gtin and set(gtin) != {"0"}:
        return gtin
    return item.item_code or ""


def _latest_per_store(chain: str, file_type: FileType):
    seen = set()
    adapter = ilp.get_adapter(chain)
    for ref in adapter.iter_files(file_type=file_type):
        key = ref.store_id or ref.name
        if key in seen:
            continue
        seen.add(key)
        yield ref


def _name_map(chain: str) -> dict[str, dict]:
    names: dict[str, dict] = {}
    taken = 0
    for ref in _latest_per_store(chain, FileType.PRICE_FULL):
        try:
            payload = ilp.download(ref)
            parsed = ilp.parse(payload)
        except Exception as exc:
            log_status("il_names_skip", {"chain": chain, "file": ref.name, "error": str(exc)[:200]})
            continue
        for item in parsed.items:
            code = item.item_code or ""
            if code and code not in names and item.name:
                names[code] = {
                    "product": item.name or "",
                    "manufacturer": item.manufacturer or "",
                    "unit": item.unit_of_measure or item.unit_qty or "",
                    "quantity": _s(item.quantity),
                }
        taken += 1
        if taken >= 2 and len(names) >= 8000:
            break
        if taken >= 4:
            break
    return names


def _stores(chain: str) -> dict[str, dict]:
    try:
        parsed = ilp.get_stores(chain)
    except Exception as exc:
        log_status("il_stores_skip", {"chain": chain, "error": str(exc)[:200]})
        return {}
    out = {}
    for store in parsed.stores:
        out[str(store.store_id).lstrip("0") or "0"] = {
            "store_name": store.name or "",
            "city": store.city or "",
            "address": store.address or "",
        }
    return out


def _store_lookup(stores: dict[str, dict], store_id: str | None) -> dict:
    if not store_id:
        return {}
    key = str(store_id).lstrip("0") or "0"
    return stores.get(key) or stores.get(str(store_id)) or {}


def collect_chain(info) -> dict:
    dest = DATA / "IL" / f"{info.slug}.csv.gz"
    marker = dest.with_name(dest.name + ".ok")
    if marker.exists():
        log_status("il_chain_skip", {"chain": info.slug, "reason": "already_downloaded"})
        return {"chain": info.slug, "skipped": True}

    names = _name_map(info.slug)
    stores = _stores(info.slug)
    writer = GzipCsv(dest, FIELDS)
    files = 0
    try:
        for ref in _latest_per_store(info.slug, FileType.PROMO_FULL):
            try:
                parsed = ilp.parse(ilp.download(ref))
            except Exception as exc:
                log_status(
                    "il_file_skip",
                    {"chain": info.slug, "file": ref.name, "error": str(exc)[:200]},
                )
                continue
            files += 1
            store = _store_lookup(stores, parsed.store_id or ref.store_id)
            store_id = parsed.store_id or ref.store_id or ""
            for promo in parsed.promotions:
                items = promo.items or [None]
                for item in items:
                    code = item.item_code if item is not None else ""
                    meta = names.get(code or "", {})
                    price = None
                    rate = None
                    min_qty = None
                    reward = None
                    if item is not None:
                        price = item.discounted_price
                        rate = item.discount_rate
                        min_qty = item.min_qty
                        reward = item.reward_type
                    if price is None:
                        price = promo.discounted_price
                    if rate is None:
                        rate = promo.discount_rate
                    if min_qty is None:
                        min_qty = promo.min_qty
                    if reward is None:
                        reward = promo.reward_type
                    writer.write(
                        {
                            "chain": info.name,
                            "chain_he": info.name_he or "",
                            "chain_id": info.chain_id or "",
                            "store_id": store_id,
                            "store_name": store.get("store_name", ""),
                            "city": store.get("city", ""),
                            "address": store.get("address", ""),
                            "barcode": _barcode(item) if item is not None else "",
                            "item_code": code or "",
                            "product": meta.get("product", ""),
                            "manufacturer": meta.get("manufacturer", ""),
                            "unit": meta.get("unit", ""),
                            "quantity": meta.get("quantity", ""),
                            "promo_id": promo.promotion_id,
                            "promo_text": promo.description or "",
                            "valid_from": promo.start_time.isoformat(sep=" ") if promo.start_time else "",
                            "valid_to": promo.end_time.isoformat(sep=" ") if promo.end_time else "",
                            "promo_price": _s(price),
                            "discount_rate": _s(rate),
                            "min_qty": _s(min_qty),
                            "reward_type": _s(reward),
                            "club_id": promo.club_id or "",
                            "remarks": promo.remarks or "",
                            "source_file": ref.name,
                            "published_at": ref.published_at.isoformat(sep=" ") if ref.published_at else "",
                        }
                    )
            if files % 25 == 0:
                log_status(
                    "il_progress",
                    {"chain": info.slug, "files": files, "rows": writer.rows, "names": len(names)},
                )
    except Exception as exc:
        writer.abort()
        raise
    else:
        writer.close()
        marker.write_text("ok", encoding="utf-8")
    summary = {
        "chain": info.slug,
        "files": files,
        "rows": writer.rows,
        "names": len(names),
        "stores": len(stores),
        "path": str(dest),
    }
    log_status("il_chain_done", summary)
    return summary


def main() -> None:
    chains = ilp.list_chains(implemented_only=True)
    summaries = []
    failures = []
    for info in chains:
        if info.sector == "pharmacy":
            continue
        try:
            summaries.append(collect_chain(info))
        except Exception as exc:
            failures.append({"chain": info.slug, "error": str(exc)[:300]})
            log_status("il_chain_fail", failures[-1])
    report = {"ok": summaries, "fail": failures}
    (DATA / "IL" / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    log_status("il_done", {"chains_ok": len(summaries), "chains_fail": len(failures)})


if __name__ == "__main__":
    main()
