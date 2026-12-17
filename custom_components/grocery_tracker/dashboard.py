"""What the dashboard card shows, worked out from the app's own API answers. Nothing here imports Home Assistant.

The card cannot read the app itself: the browser cannot reach the app's address, and holds no token. So the card asks this integration over Home Assistant's websocket,
and this module turns the app's answers into plain, already-checked groups of products for the card to draw.

Two views:
  tracked  one section for each thing you track, laid out like the app's Tracking page: its name and how many products match it, and a row of the products themselves.
           A row is by default the cheapest product at each store (so they compare), then the next cheapest, up to the number asked for
  stores   the cheapest products at each store (every profile of one website is one store, as on the Products page)
"auto" is tracked when at least one tracked item is on this week's lists, and stores otherwise.

Everything a product carries comes from a web page (or, for an AI catalogue profile, from a model), so it is cleaned here: text is one short line, a picture or a link is only
kept when it is a plain https address, and a crop box is only kept when it is four sensible numbers. The card draws all of it as text, never as HTML.
"""
from __future__ import annotations

import asyncio
import re
from datetime import datetime, timezone
from typing import Any, Protocol
from urllib.parse import urlsplit

VIEWS = ("auto", "tracked", "stores")
MODES = ("mixed", "stores", "cheapest")
DEFAULT_MODE = "mixed"
DEFAULT_PER = 6                  # products in each store, for the stores view
MIN_PER, MAX_PER = 1, 12
DEFAULT_MATCHES = 8              # products shown for each tracked item
MIN_MATCHES, MAX_MATCHES = 1, 20
DEFAULT_ITEMS = 10               # tracked items shown (the rest are in the app)
MIN_ITEMS, MAX_ITEMS = 1, 30
TRACKED_MAX = MAX_ITEMS
HISTORY_WEEKS = 8                # weeks of price history, when it is asked for
HISTORY_PARALLEL = 4             # history is asked for four items at a time, so a long list is not a burst of requests
FETCH_SLACK = 4                  # fetch this many times what is shown from each store, so duplicates and sold-out items can be skipped
FETCH_MAX = 100
NAME_CHARS = 120
STORE_CHARS = 60

_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_SITE_SUFFIXES = ("com", "net", "org", "co", "gov", "edu")


class Client(Protocol):
    """What fetch_and_build needs from the API client (api.GroceryTrackerClient has all three)."""

    async def tracked_full(self) -> dict[str, Any]: ...

    async def products(self, store: str, limit: int) -> list[dict[str, Any]]: ...

    async def history(self, item_id: str) -> dict[str, Any]: ...


# ---- cleaning what came from a web page ----
def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def text(value: Any, limit: int = NAME_CHARS) -> str:
    """One short line: control characters and runs of spaces folded away, and cut to `limit` characters."""
    line = " ".join(_CONTROL.sub(" ", str(value if value is not None else "")).split())
    return line if len(line) <= limit else line[: limit - 1].rstrip() + "\u2026"


def number(value: Any) -> float | None:
    """A real number, or None. Booleans and strings are not prices."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value or abs(value) == float("inf"):
        return None
    return float(value)


def price(value: Any) -> float | None:
    found = number(value)
    return found if found is not None and found > 0 else None


def https(value: Any) -> str | None:
    """The address if it is a plain https address, else None. A card shows pictures and opens links from here, so nothing else is let through."""
    if not isinstance(value, str) or not value.strip() or len(value) > 600:
        return None
    address = value.strip()
    try:
        parts = urlsplit(address)
    except ValueError:
        return None
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password or re.search(r"[\s\x00-\x1f\x7f]", address):
        return None
    return address


def box(value: Any) -> list[float] | None:
    """Where a product is on its page picture, [y_min, x_min, y_max, x_max] from 0 to 1000 across the whole picture, or None when it is not a sensible box."""
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        return None
    numbers = [number(v) for v in value]
    if any(n is None or not 0 <= n <= 1000 for n in numbers):
        return None
    y0, x0, y1, x1 = numbers
    return [round(n, 1) for n in numbers] if y1 > y0 and x1 > x0 else None


def usable(row: dict[str, Any]) -> bool:
    """Can it be bought: it has a price, and the app does not say it is sold out."""
    return price(row.get("price")) is not None and row.get("available") is not False


def tile(row: dict[str, Any], *, special: bool | None = None, under_target: bool = False, drop: bool = False, target: Any = None) -> dict[str, Any]:
    """One product as the card draws it. `prev` is what the same product cost last week (app 0.39.1 and later send it), and `moved` is how much its price changed since:
    below zero is cheaper, above zero is dearer, and None when it did not change or last week's price is not known."""
    cost = price(row.get("price"))
    was = price(row.get("was_price"))
    prev = price(row.get("prev_price"))
    moved = round(cost - prev, 2) if cost is not None and prev is not None and abs(cost - prev) >= 0.005 else None
    return {
        "name": text(row.get("name")),
        "size": text(row.get("size"), 40) or None,
        "price": cost,
        "was_price": was if was is not None and cost is not None and was > cost else None,
        "prev": prev,
        "moved": moved,
        "unit_price": text(row.get("unit_price"), 40) or None,
        "store": text(row.get("store_name") or row.get("store"), STORE_CHARS) or None,
        "image": https(row.get("image")),
        "box": box(row.get("image_box")),
        "url": https(row.get("url")),
        "special": bool(row.get("on_special")) if special is None else bool(special),
        "under_target": bool(under_target),
        "drop": bool(drop),
        "target": price(target),
        "sold_out": row.get("available") is False,
        "ai": row.get("read_by") == "ai",
        "page": int(row["catalogue_page"]) if isinstance(row.get("catalogue_page"), int) and not isinstance(row.get("catalogue_page"), bool) else None,
    }


# ---- stores: one for each website ----
def site_base(site: Any) -> str:
    """The part of a web address that names the store: woolworths.com.au -> woolworths, shop.coles.com.au -> coles."""
    parts = [p for p in str(site or "").lower().split(".") if p]
    if not parts:
        return ""
    if len(parts) >= 3 and parts[-2] in _SITE_SUFFIXES:
        return parts[-3]
    return parts[-2] if len(parts) >= 2 else parts[0]


def _plain(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower())


def group_name(site: Any, names: list[str]) -> str:
    """What to call the profiles of one website: the words at the start of one of their names that spell the website (Woolworths - CAT and Woolworths AI give
    Woolworths for woolworths.com.au), else the text before ' - ' when every profile has the same, else the website's own name. The same rule as the Products page."""
    names = [str(n).strip() for n in names if str(n).strip()]
    base = site_base(site)
    if base:
        for name in names:
            words = name.split()
            for count in range(1, min(len(words), 4) + 1):
                candidate = " ".join(words[:count]).strip(" -\u2013\u2014:|")
                if candidate and _plain(candidate) == _plain(base):
                    return candidate
    if names and all(" - " in n for n in names) and len({n.split(" - ")[0].strip() for n in names}) == 1:
        return names[0].split(" - ")[0].strip()
    return base.capitalize() if base else (names[0] if names else "")


def store_groups(stores: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The stores (from the app's status) as groups, one for each website, in the order the app lists them: {id, name, keys, products}.
    A profile with no website is a group of its own."""
    order: list[str] = []
    found: dict[str, dict[str, Any]] = {}
    for store in stores:
        key = text(store.get("key"), 80)
        if not key:
            continue
        site = text(store.get("site"), 120)
        gid = site or key
        if gid not in found:
            found[gid] = {"id": gid, "site": site, "names": [], "keys": [], "products": 0}
            order.append(gid)
        group = found[gid]
        group["names"].append(text(store.get("name"), STORE_CHARS) or key)
        group["keys"].append(key)
        count = number(store.get("products"))
        group["products"] += int(count) if count is not None and count > 0 else 0
    return [{"id": g["id"], "name": group_name(g["site"], g["names"]), "keys": g["keys"], "products": g["products"]} for g in (found[i] for i in order)]


# ---- the tracked view ----
def _rank(item: dict[str, Any]) -> int:
    """Smaller is more worth looking at, in the order of the app's Tracking page: under target, then a price drop, then on special, then anything seen."""
    if item.get("below_target"):
        return 0
    change = number(item.get("price_change"))
    if change is not None and change < 0:
        return 1
    if item.get("on_special"):
        return 2
    return 3


def ranked(payload: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    """(the tracked items that have something to show, most interesting first; the ones that do not; how many there are in all) from the app's /tracked answer."""
    items = [i for i in _list(_dict(payload).get("tracked")) if isinstance(i, dict) and i.get("id")]
    seen = [i for i in items if i.get("seen") and any(isinstance(m, dict) and price(m.get("price")) is not None for m in _list(i.get("matches")))]
    seen.sort(key=lambda i: (_rank(i), text(i.get("label")).casefold()))
    shown = {id(i) for i in seen}
    return seen, [i for i in items if id(i) not in shown], len(items)


def shown_items(payload: Any, items: int) -> list[dict[str, Any]]:
    """The tracked items the card will draw: the first `items` of the ranked list."""
    return ranked(payload)[0][: min(MAX_ITEMS, max(MIN_ITEMS, int(items)))]


def change_of(item: dict[str, Any]) -> dict[str, Any] | None:
    """How this week's lowest price compares with last week's, as the Tracking page says it: {kind: down|up|same|new, amount, was}, or None with nothing to compare."""
    if item.get("new_this_week"):
        return {"kind": "new", "amount": None, "was": None}
    delta, was = number(item.get("price_change")), price(item.get("last_week_lowest"))
    if delta is None or was is None:
        return None
    kind = "down" if delta < -0.004 else "up" if delta > 0.004 else "same"
    return {"kind": kind, "amount": round(abs(delta), 2) if kind != "same" else None, "was": was}


def history_points(response: Any, weeks: int = HISTORY_WEEKS) -> list[float]:
    """The lowest price in each of the last few weeks, oldest first, from the app's /tracked/<id>/history answer. One week is no history, so it gives none."""
    rows = [r for r in _list(_dict(response).get("history")) if isinstance(r, dict)]
    rows.sort(key=lambda r: str(r.get("release") or ""), reverse=True)                  # newest first, whatever order it came in
    points = [price(r.get("lowest_price")) for r in rows[:weeks]]
    found = [round(p, 2) for p in points if p is not None]
    found.reverse()
    return found if len(found) >= 2 else []


def per_store_rows(item: dict[str, Any]) -> list[dict[str, Any]]:
    """The cheapest product in each store, cheapest first. The app's own list when it sends one (app 0.39 and later, which never leaves a store out). Otherwise the first
    match of each store among the matches it did send, and then, for a store that only the by-store prices know, a row with a price and no photo."""
    rows = [r for r in _list(item.get("store_best")) if isinstance(r, dict) and price(r.get("price")) is not None]
    if not rows:
        taken: set[Any] = set()
        for row in sorted((m for m in _list(item.get("matches")) if isinstance(m, dict) and price(m.get("price")) is not None), key=lambda m: price(m.get("price")) or 0):
            key = row.get("store") or row.get("store_name")
            if key not in taken:
                taken.add(key)
                rows.append(row)
    have = {r.get("store") for r in rows}
    for entry in _list(item.get("by_store")):
        if isinstance(entry, dict) and entry.get("store") not in have and price(entry.get("lowest_price")) is not None:
            rows.append({"store": entry.get("store"), "store_name": entry.get("store_name"), "name": entry.get("name"), "price": entry.get("lowest_price"),
                         "unit_price": entry.get("unit_price"), "on_special": entry.get("on_special")})
    rows.sort(key=lambda r: (price(r.get("price")) or 0, text(r.get("store_name") or r.get("store")).casefold()))
    return rows


def cheapest_rows(item: dict[str, Any]) -> list[dict[str, Any]]:
    """The cheapest matches overall, cheapest first (the app sends them in that order, but it is not relied on)."""
    return sorted((m for m in _list(item.get("matches")) if isinstance(m, dict) and price(m.get("price")) is not None), key=lambda m: price(m.get("price")) or 0)


def _same_product(row: dict[str, Any]) -> tuple[str, str, float | None]:
    """What makes two rows the same product: the same store, the same id (or name), the same price."""
    return (str(row.get("store") or row.get("store_name") or ""), str(row.get("id") or row.get("name") or ""), price(row.get("price")))


def mixed_rows(item: dict[str, Any], matches: int) -> list[dict[str, Any]]:
    """`matches` products: the cheapest in every store first (so every store is there to compare), then the next cheapest of the rest until the row is full, all in price
    order. With more stores than `matches`, the cheapest stores. A keyword with 21 matches in 3 stores is no longer a row of 3."""
    stores = per_store_rows(item)
    chosen = stores[:matches]
    taken = {_same_product(r) for r in chosen}
    for row in cheapest_rows(item):
        if len(chosen) >= matches:
            break
        key = _same_product(row)
        if key not in taken:
            taken.add(key)
            chosen.append(row)
    chosen.sort(key=lambda r: (price(r.get("price")) or 0, text(r.get("name")).casefold()))
    return chosen


def rows_for(item: dict[str, Any], matches: int, mode: str) -> list[dict[str, Any]]:
    if mode == "cheapest":
        return cheapest_rows(item)[:matches]
    if mode == "stores":
        return per_store_rows(item)[:matches]
    return mixed_rows(item, matches)


def item_section(item: dict[str, Any], matches: int, mode: str, points: list[float]) -> dict[str, Any]:
    """One tracked item as a section: its heading facts and the products to draw."""
    rows = rows_for(item, matches, mode)
    prices = [price(r.get("price")) for r in rows]
    lowest = price(item.get("lowest_price")) or min((p for p in prices if p is not None), default=None)
    tiles = []
    for row in rows:
        made = tile(row)
        cost = made["price"]
        best = lowest is not None and cost is not None and cost - lowest < 0.005
        made["cheapest"] = bool(best)
        made["diff"] = round(cost - lowest, 2) if lowest is not None and cost is not None and not best else None
        tiles.append(made)
    count = item.get("match_count")
    count = int(count) if isinstance(count, int) and not isinstance(count, bool) and count >= 0 else len(_list(item.get("matches")))
    return {
        "id": text(item.get("id"), 40),
        "kind": "tracked",
        "title": text(item.get("label"), 60),
        "meta": f"{count} match{'' if count == 1 else 'es'}",
        "count": count,
        "lowest": lowest,
        "special": bool(item.get("on_special")),
        "under_target": bool(item.get("below_target")),
        "target": price(item.get("target_price")),
        "change": change_of(item),
        "history": points,
        "products": tiles,
        "more": max(0, count - len(tiles)),
    }


def tracked_sections(payload: Any, matches: int, mode: str, items: int, histories: dict[str, list[float]] | None = None
                     ) -> tuple[list[dict[str, Any]], list[str], dict[str, int], int]:
    """(one section for each tracked item, the labels not seen this week, counts, how many tracked items are not drawn because of the limit)."""
    seen, missing, total = ranked(payload)
    limit = min(MAX_ITEMS, max(MIN_ITEMS, int(items)))
    matches = min(MAX_MATCHES, max(MIN_MATCHES, int(matches)))
    mode = mode if mode in MODES else DEFAULT_MODE
    sections = [item_section(i, matches, mode, (histories or {}).get(str(i.get("id")), [])) for i in seen[:limit]]
    counts = {"tracked": total, "seen": len(seen), "on_special": sum(1 for i in seen if i.get("on_special")), "under_target": sum(1 for i in seen if i.get("below_target"))}
    return sections, [t for t in (text(i.get("label"), 60) for i in missing) if t], counts, max(0, len(seen) - limit)


# ---- the stores view ----
def stores_sections(stores: list[dict[str, Any]], products: dict[str, list[dict[str, Any]]], per: int) -> list[dict[str, Any]]:
    """The cheapest `per` products in each store group. A product two profiles of one website both list at one price is shown once."""
    sections = []
    for group in store_groups(stores):
        rows = [r for key in group["keys"] for r in _list(products.get(key)) if isinstance(r, dict) and usable(r)]
        rows.sort(key=lambda r: (price(r.get("price")) or 0, text(r.get("name")).casefold()))
        seen: set[tuple[str, float]] = set()
        shown: list[dict[str, Any]] = []
        for row in rows:
            key = (text(row.get("name")).casefold(), price(row.get("price")) or 0.0)
            if key in seen:
                continue
            seen.add(key)
            shown.append(tile(row))
            if len(shown) >= per:
                break
        if shown:
            sections.append({"id": group["id"], "kind": "store", "title": group["name"], "meta": f"{group['products']} items" if group["products"] else "",
                             "count": group["products"], "products": shown})
    return sections


def build(view: str, tracked_payload: dict[str, Any] | None, products: dict[str, list[dict[str, Any]]], stores: list[dict[str, Any]], per: int, now: datetime | None = None,
          *, matches: int = DEFAULT_MATCHES, mode: str = DEFAULT_MODE, items: int = DEFAULT_ITEMS, histories: dict[str, list[float]] | None = None) -> dict[str, Any]:
    """The answer the card gets. `view` may be auto, tracked or stores; the answer says which one it is."""
    per = min(MAX_PER, max(MIN_PER, int(per)))
    sections: list[dict[str, Any]] = []
    not_seen: list[str] = []
    more_items = 0
    counts = {"tracked": 0, "seen": 0, "on_special": 0, "under_target": 0}
    if tracked_payload is not None:
        sections, not_seen, counts, more_items = tracked_sections(tracked_payload, matches, mode, items, histories)
    resolved = view if view in ("tracked", "stores") else ("tracked" if counts["seen"] else "stores")
    if resolved == "stores":
        sections, not_seen, more_items = stores_sections(stores, products, per), [], 0
    empty = None
    if not sections:
        empty = ("no_tracked" if not counts["tracked"] else "none_seen") if resolved == "tracked" else "no_products"
    return {
        "view": resolved,
        "title": "Your tracked items" if resolved == "tracked" else "The cheapest at each store",
        "updated": (now or datetime.now(timezone.utc)).isoformat(timespec="seconds"),
        "counts": counts,
        "sections": sections,
        "more_items": more_items,
        "not_seen": not_seen[:12],
        "not_seen_more": max(0, len(not_seen) - 12),
        "empty": empty,
    }


def wanted_from(view: str, per: int) -> int:
    """How many products to ask the app for, for each store."""
    return min(FETCH_MAX, min(MAX_PER, max(MIN_PER, int(per))) * FETCH_SLACK + 8)


async def fetch_histories(client: Client, ids: list[str]) -> dict[str, list[float]]:
    """The recent price history of each item, a few at a time. A history that cannot be read is just left out: it is an extra, and never stops the card."""
    gate = asyncio.Semaphore(HISTORY_PARALLEL)

    async def one(item_id: str) -> tuple[str, list[float]]:
        async with gate:
            try:
                return item_id, history_points(await client.history(item_id))
            except Exception:  # noqa: BLE001 - a failed extra is an empty one
                return item_id, []

    return dict(await asyncio.gather(*(one(i) for i in ids)))


async def fetch_and_build(client: Client, stores: list[dict[str, Any]], view: str, per: int, now: datetime | None = None, *, matches: int = DEFAULT_MATCHES,
                          mode: str = DEFAULT_MODE, items: int = DEFAULT_ITEMS, history: bool = False) -> dict[str, Any]:
    """Ask the app only for what the view needs, then build the answer. Tracked needs one call (and one more for the history of each item shown, only when `history` is
    asked for: the card no longer draws it); stores needs one call for each store, asked together."""
    if view not in VIEWS:
        view = "auto"
    per = min(MAX_PER, max(MIN_PER, int(per)))
    tracked = await client.tracked_full() if view in ("auto", "tracked") else None
    resolved = view
    if view == "auto":
        resolved = "tracked" if ranked(tracked)[0] else "stores"
    products: dict[str, list[dict[str, Any]]] = {}
    histories: dict[str, list[float]] = {}
    if resolved == "stores":
        keys = [text(s.get("key"), 80) for s in stores if text(s.get("key"), 80)]
        limit = wanted_from(resolved, per)
        answers = await asyncio.gather(*(client.products(key, limit) for key in keys))
        products = dict(zip(keys, answers))
    elif history:
        histories = await fetch_histories(client, [str(i["id"]) for i in shown_items(tracked, items)])
    return build(resolved, tracked if resolved == "tracked" else None, products, stores, per, now, matches=matches, mode=mode, items=items, histories=histories)
