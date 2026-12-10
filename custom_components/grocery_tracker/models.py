"""Turns the app's JSON into the plain values the entities show. Nothing here imports Home Assistant."""
from __future__ import annotations

from typing import Any

from .const import MAX_ATTRIBUTE_ITEMS

STORE_STATES = ["idle", "queued", "collecting", "waiting", "retrying", "stopped"]


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _number(value: Any) -> float | None:
    """A real number, or None. Booleans and strings are not prices."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


# ---- Basket ----
def basket_total(data: dict[str, Any]) -> float | None:
    """The total with each item bought where it is cheapest. None when nothing on the list has a price this week."""
    basket = _dict(data.get("basket"))
    if not basket.get("priced_items"):
        return None
    return _number(basket.get("cheapest_total"))


def basket_attributes(data: dict[str, Any]) -> dict[str, Any]:
    basket = _dict(data.get("basket"))
    return {
        "items": basket.get("items"),
        "priced_items": basket.get("priced_items"),
        "not_seen": _list(basket.get("not_seen"))[:MAX_ATTRIBUTE_ITEMS],
        "stores_in_split": _list(basket.get("stores_in_split")),
        "any_partial_store": basket.get("any_partial_store"),
        "per_store": [
            {
                "store": s.get("store_name") or s.get("store"),
                "total": s.get("total"),
                "priced": s.get("priced"),
                "of": s.get("of"),
                "complete": s.get("complete"),
                "partial": s.get("partial"),
                "cheapest_for": s.get("cheapest_for"),
            }
            for s in _list(basket.get("per_store"))
            if isinstance(s, dict)
        ],
    }


def best_single_store(data: dict[str, Any]) -> str | None:
    basket = _dict(data.get("basket"))
    return basket.get("best_single_store_name") or None


def best_single_store_attributes(data: dict[str, Any]) -> dict[str, Any]:
    basket = _dict(data.get("basket"))
    return {"total": basket.get("best_single_store_total")}


def basket_savings(data: dict[str, Any]) -> float | None:
    """What splitting the shop saves over the cheapest single store. None when no single store prices everything."""
    return _number(_dict(data.get("basket")).get("savings_vs_best_single_store"))


# ---- Tracking summary ----
def tracked_items(data: dict[str, Any]) -> list[dict[str, Any]]:
    return [i for i in _list(_dict(data.get("tracked")).get("tracked")) if isinstance(i, dict) and i.get("id")]


def tracked_count(data: dict[str, Any]) -> int:
    return len(tracked_items(data))


def tracked_summary(data: dict[str, Any], key: str) -> int:
    """on_special, below_target or not_seen, as the app counts them."""
    return int(_number(_dict(_dict(data.get("tracked")).get("summary")).get(key)) or 0)


def find_item(data: dict[str, Any], item_id: str) -> dict[str, Any] | None:
    return next((i for i in tracked_items(data) if i["id"] == item_id), None)


def item_price(item: dict[str, Any]) -> float | None:
    """The lowest price this week, or None when nothing matched."""
    return _number(item.get("lowest_price")) if item.get("seen") else None


def item_attributes(item: dict[str, Any]) -> dict[str, Any]:
    best = next((m for m in _list(item.get("matches")) if isinstance(m, dict)), {})
    return {
        "search": item.get("value"),
        "store_filter": item.get("store") or "any",
        "quantity": item.get("qty", 1),
        "target_price": item.get("target_price"),
        "seen_this_week": bool(item.get("seen")),
        "matches": item.get("match_count"),
        "on_special": bool(item.get("on_special")),
        "below_target": bool(item.get("below_target")),
        "new_this_week": bool(item.get("new_this_week")),
        "last_week_lowest": item.get("last_week_lowest"),
        "price_change": item.get("price_change"),
        "cheapest_store": item.get("cheapest_store_name"),
        "cheapest_tie": bool(item.get("cheapest_tie")),
        "cheapest_product": best.get("name"),
        "by_store": [
            {
                "store": e.get("store_name"),
                "price": e.get("lowest_price"),
                "on_special": e.get("on_special"),
                "partial": e.get("partial"),
            }
            for e in _list(item.get("by_store"))
            if isinstance(e, dict)
        ],
    }


# ---- Alerts and status ----
def problem(data: dict[str, Any]) -> bool:
    return bool(_dict(data.get("status")).get("problem"))


def alert_counts(data: dict[str, Any]) -> dict[str, int]:
    counts = _dict(_dict(data.get("alerts")).get("counts")) or _dict(_dict(data.get("status")).get("alerts"))
    return {name: int(_number(counts.get(name)) or 0) for name in ("error", "warning", "info")}


def alert_total(data: dict[str, Any]) -> int:
    """Errors plus warnings. Informational notes are not counted as something needing attention."""
    counts = alert_counts(data)
    return counts["error"] + counts["warning"]


def alert_attributes(data: dict[str, Any]) -> dict[str, Any]:
    found = [a for a in _list(_dict(data.get("alerts")).get("alerts")) if isinstance(a, dict)]
    return {
        **alert_counts(data),
        "alerts": [
            {"severity": a.get("severity"), "store": a.get("store"), "title": a.get("title"), "detail": a.get("detail")}
            for a in found[:MAX_ATTRIBUTE_ITEMS]
        ],
    }


def collecting_now(data: dict[str, Any]) -> list[str]:
    return [str(n) for n in _list(_dict(data.get("status")).get("collecting_now"))]


def stores(data: dict[str, Any]) -> list[dict[str, Any]]:
    return [s for s in _list(_dict(data.get("status")).get("stores")) if isinstance(s, dict) and s.get("key")]


def find_store(data: dict[str, Any], key: str) -> dict[str, Any] | None:
    return next((s for s in stores(data) if s["key"] == key), None)


def store_state(store: dict[str, Any]) -> str | None:
    """One of STORE_STATES. Anything the app might add later shows as unknown instead of breaking the enum."""
    state = store.get("state")
    return state if state in STORE_STATES else None


def store_attributes(store: dict[str, Any]) -> dict[str, Any]:
    return {
        "site": store.get("site"),
        "week_start": store.get("week_start"),
        "week_end": store.get("week_end"),
        "schedule_enabled": store.get("schedule_enabled"),
        "pages_saved": store.get("pages_saved"),
        "pages_estimated": store.get("pages_estimated"),
        "failures_in_a_row": store.get("failures_in_a_row"),
        "failure_limit": store.get("failure_limit"),
        "last_failure": store.get("last_failure"),
    }
