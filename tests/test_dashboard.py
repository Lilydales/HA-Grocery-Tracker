"""What the dashboard card is given: grouping, ordering, cleaning and the calls made to the app. Nothing here needs Home Assistant."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from custom_components.grocery_tracker import const, dashboard

NOW = datetime(2026, 12, 16, 22, 40, tzinfo=timezone.utc)
ROOT = Path(__file__).parent.parent / "custom_components" / "grocery_tracker"


def row(name="Milk 2L", price=3.0, **extra):
    """A product as the app's API gives it (the same fields as its public_row)."""
    base = {"store": "coles", "store_name": "Coles", "id": name.lower().replace(" ", "-"), "name": name, "brand": None, "size": None, "price": price, "was_price": None,
            "saving": None, "unit_price": None, "promotion": None, "on_special": False, "available": None, "url": f"https://shop.example/p/{name.replace(' ', '-')}",
            "image": f"https://img.example/{name.replace(' ', '-')}.png", "release": "2026-12-16", "state": "current"}
    return {**base, **extra}


def item(label="milk", matches=None, **extra):
    """A tracked item as the app's /tracked gives it."""
    base = {"id": label, "label": label, "kind": "keyword", "value": label, "store": None, "target_price": None, "qty": 1, "by_store": [], "match_count": len(matches or []),
            "matches": matches if matches is not None else [row()], "seen": True, "lowest_price": 3.0, "on_special": False, "below_target": False, "price_change": None,
            "seen_last_week": False, "last_week_lowest": None, "new_this_week": False}
    return {**base, **extra}


def store(key, name, site, products=10):
    return {"key": key, "name": name, "site": site, "products": products}


# ---- cleaning what came from a web page ----
def test_text_is_one_short_line():
    assert dashboard.text("Line one\nline two\ttab\x00\x07 end") == "Line one line two tab end"
    assert dashboard.text("x" * 200, 10) == "x" * 9 + "\u2026"
    assert (dashboard.text(None), dashboard.text(""), dashboard.text(12.5)) == ("", "", "12.5")


def test_text_is_not_turned_into_html_or_changed_beyond_whitespace():
    nasty = '<img src=x onerror=alert(1)> [a](javascript:x) | *b* https://evil.example'
    assert dashboard.text(nasty, 200) == nasty                     # the card draws text as text, so nothing here needs escaping


@pytest.mark.parametrize(
    "value",
    ["https://img.example/a.png", "https://img.example/a.png?x=1&y=2", " https://img.example/a.png "],
)
def test_https_addresses_are_kept(value):
    assert dashboard.https(value) == value.strip()


@pytest.mark.parametrize(
    "value",
    ["http://img.example/a.png", "javascript:alert(1)", "data:image/png;base64,AAAA", "//img.example/a.png", "/local.png", "", None, 42, "https://", "https://u:p@host/a",
     "https://img.example/a b.png", "https://x/" + "a" * 700],
)
def test_anything_else_is_dropped(value):
    assert dashboard.https(value) is None


def test_a_crop_box_must_be_four_sensible_numbers():
    assert dashboard.box([500, 250, 750, 500]) == [500, 250, 750, 500]
    assert dashboard.box((10.04, 20, 300, 400)) == [10.0, 20, 300, 400]
    for bad in (None, [], [1, 2, 3], [1, 2, 3, 4, 5], "a,b,c,d", [10, 10, 5, 20], [10, 10, 20, 5], [-1, 0, 5, 5], [0, 0, 5, 1001], [0, 0, 5, True], [0, 0, 5, None], [0, 0, 5, float("nan")], {"y": 1}):
        assert dashboard.box(bad) is None, bad


def test_prices_are_real_positive_numbers():
    assert dashboard.price(2) == 2.0
    for bad in (0, -1, None, True, "3", float("nan"), float("inf")):
        assert dashboard.price(bad) is None, bad


def test_a_product_that_can_be_bought():
    assert dashboard.usable(row(price=3, available=None))
    assert dashboard.usable(row(price=3, available=True))
    for bad in (row(price=0), row(price=None), row(price=3, available=False), {}):
        assert not dashboard.usable(bad)


# ---- one product ----
def test_a_tile_carries_what_the_card_draws_and_nothing_else():
    made = dashboard.tile(row(size="2L", was_price=4.5, unit_price="$1.50 per L", on_special=True, image_box=[500, 250, 750, 500], read_by="ai", catalogue_page=12))
    assert made == {"name": "Milk 2L", "size": "2L", "price": 3.0, "was_price": 4.5, "unit_price": "$1.50 per L", "store": "Coles", "image": "https://img.example/Milk-2L.png",
                    "box": [500, 250, 750, 500], "url": "https://shop.example/p/Milk-2L", "special": True, "under_target": False, "drop": False, "target": None, "ai": True, "page": 12}


def test_a_was_price_that_is_not_above_the_price_is_dropped():
    assert dashboard.tile(row(price=3, was_price=3))["was_price"] is None
    assert dashboard.tile(row(price=3, was_price=2))["was_price"] is None
    assert dashboard.tile(row(price=3, was_price=3.01))["was_price"] == 3.01


def test_a_tile_never_carries_a_picture_or_link_that_is_not_https():
    made = dashboard.tile(row(image="http://img.example/a.png", url="javascript:alert(1)", image_box="nonsense", catalogue_page="12"))
    assert (made["image"], made["url"], made["box"], made["page"]) == (None, None, None, None)
    assert json.dumps(made)                                          # and it is plain data


def test_the_special_flag_can_be_decided_by_the_caller():
    assert dashboard.tile(row(on_special=False), special=True)["special"] is True
    assert dashboard.tile(row(on_special=True), special=False)["special"] is False
    assert dashboard.tile(row(on_special=True))["special"] is True


# ---- stores: one for each website ----
@pytest.mark.parametrize(
    ("site", "expected"),
    [("woolworths.com.au", "woolworths"), ("www.woolworths.com.au", "woolworths"), ("shop.coles.com.au", "coles"), ("aldi.com.au", "aldi"), ("chemistwarehouse.com.au", "chemistwarehouse"),
     ("example.org", "example"), ("example.co.nz", "example"), ("localhost", "localhost"), ("", ""), (None, "")],
)
def test_the_store_is_the_part_of_the_address_that_names_it(site, expected):
    assert dashboard.site_base(site) == expected


@pytest.mark.parametrize(
    ("site", "names", "expected"),
    [("woolworths.com.au", ["Woolworths - CAT", "Woolworths - Cleaning"], "Woolworths"), ("chemistwarehouse.com.au", ["Chemist Warehouse - Mouth Wash"], "Chemist Warehouse"),
     ("aldi.com.au", ["ALDI Special Buys"], "ALDI"), ("coles.com.au", ["Coles"], "Coles"), ("woolworths.com.au", ["Weekly Specials", "Woolworths AI"], "Woolworths"),
     ("shop.coles.com.au", ["Weekly Specials"], "Coles"), ("example.org", ["Alpha - One", "Alpha - Two"], "Alpha"), ("example.org", ["Alpha - One", "Beta - Two"], "Example"),
     ("", ["Alone"], "Alone"), ("", [], "")],
)
def test_a_group_is_named_like_the_products_page_names_it(site, names, expected):
    assert dashboard.group_name(site, names) == expected


def test_profiles_of_one_website_are_one_group_in_the_apps_order():
    groups = dashboard.store_groups([store("coles", "Coles", "coles.com.au", 40), store("p1", "Woolworths - CAT", "woolworths.com.au", 30), store("p2", "Aldi", "aldi.com.au", 5),
                                     store("p3", "Woolworths AI", "woolworths.com.au", 12), store("p4", "Loose end", "", 3)])
    assert [(g["name"], g["keys"], g["products"]) for g in groups] == [("Coles", ["coles"], 40), ("Woolworths", ["p1", "p3"], 42), ("Aldi", ["p2"], 5), ("Loose end", ["p4"], 3)]


def test_a_store_with_no_key_or_a_bad_count_does_not_break_the_groups():
    groups = dashboard.store_groups([{"name": "No key"}, {"key": "a", "name": "A", "site": "a.example", "products": "many"}, {"key": "b", "name": "B", "site": "a.example", "products": -4}])
    assert [(g["keys"], g["products"]) for g in groups] == [(["a", "b"], 0)]


# ---- the stores view ----
def test_the_cheapest_in_each_store_group_in_order_with_duplicates_and_unbuyables_left_out():
    stores = [store("coles", "Coles", "coles.com.au", 40), store("p1", "Woolworths - CAT", "woolworths.com.au", 30), store("p3", "Woolworths AI", "woolworths.com.au", 12)]
    products = {
        "coles": [row("Bread", 4.0), row("Apple Pack", 2.0), row("Sold Out", 0.5, available=False), row("Free", 0), row("Rice", 5.0)],
        "p1": [row("Milk 2L", 2.8, store="p1", store_name="Woolworths - CAT"), row("Tea", 3.5, store="p1", store_name="Woolworths - CAT")],
        "p3": [row("Milk 2L", 2.8, store="p3", store_name="Woolworths AI"), row("Honey", 6.0, store="p3", store_name="Woolworths AI")],
    }
    sections = dashboard.stores_sections(stores, products, 3)
    assert [(s["title"], s["meta"], s["count"]) for s in sections] == [("Coles", "40 items", 40), ("Woolworths", "42 items", 42)]
    assert [t["name"] for t in sections[0]["products"]] == ["Apple Pack", "Bread", "Rice"]            # cheapest first; sold out and free are not shown
    assert [t["name"] for t in sections[1]["products"]] == ["Milk 2L", "Tea", "Honey"]                  # Milk 2L at the same price from both profiles is shown once


def test_a_group_with_nothing_to_buy_is_left_out():
    sections = dashboard.stores_sections([store("a", "A", "a.example"), store("b", "B", "b.example")], {"a": [row("X", 0)], "b": [row("Y", 2)]}, 6)
    assert [s["title"] for s in sections] == ["B"]


def test_equal_prices_are_ordered_by_name():
    sections = dashboard.stores_sections([store("a", "A", "a.example")], {"a": [row("Zebra", 2), row("apple", 2), row("Mango", 2)]}, 6)
    assert [t["name"] for t in sections[0]["products"]] == ["apple", "Mango", "Zebra"]


# ---- the tracked view ----
def test_tracked_items_are_their_cheapest_match_most_interesting_first():
    cheap = row("Milk Cheap", 2.0, store_name="Aldi", on_special=True)
    dear = row("Milk Dear", 3.0, store_name="Coles")
    payload = {"tracked": [
        item("bread", [row("Bread", 4.0)], on_special=True),
        item("milk", [cheap, dear], on_special=True, below_target=True, target_price=2.5),
        item("eggs", [row("Eggs", 5.0)], price_change=-0.5),
        item("tea", [row("Tea", 3.0)]),
        item("caviar", [], seen=False),
    ]}
    sections, not_seen, counts, total = dashboard.tracked_section(payload)
    (section,) = sections
    assert [(t["label"], t["name"]) for t in section["products"]] == [("milk", "Milk Cheap"), ("eggs", "Eggs"), ("bread", "Bread"), ("tea", "Tea")]
    first = section["products"][0]
    assert (first["price"], first["store"], first["under_target"], first["special"], first["target"]) == (2.0, "Aldi", True, True, 2.5)
    assert section["products"][1]["drop"] is True
    assert (not_seen, total, counts) == (["caviar"], 5, {"tracked": 5, "seen": 4, "on_special": 2, "under_target": 1})


def test_an_item_seen_but_with_nothing_to_show_counts_as_not_seen():
    sections, not_seen, counts, _ = dashboard.tracked_section({"tracked": [item("odd", [], seen=True), item("milk")]})
    assert ([t["label"] for t in sections[0]["products"]], not_seen, counts["seen"]) == (["milk"], ["odd"], 1)


def test_no_more_tracked_items_are_shown_than_the_limit():
    payload = {"tracked": [item(f"item{n:02d}", [row(f"P{n}", 1 + n)]) for n in range(dashboard.TRACKED_MAX + 8)]}
    sections, _, counts, _ = dashboard.tracked_section(payload)
    assert len(sections[0]["products"]) == dashboard.TRACKED_MAX
    assert counts["seen"] == dashboard.TRACKED_MAX + 8


@pytest.mark.parametrize("payload", [None, {}, {"tracked": None}, {"tracked": "x"}, {"tracked": [1, "a", None, {}]}])
def test_nonsense_from_the_app_gives_nothing_not_an_error(payload):
    assert dashboard.tracked_section(payload or {})[:1] == ([],)


# ---- the answer ----
def test_auto_is_tracked_when_something_is_seen_and_stores_when_not():
    stores = [store("coles", "Coles", "coles.com.au")]
    products = {"coles": [row("Bread", 4.0)]}
    seen = {"tracked": [item("milk")]}
    none_seen = {"tracked": [item("caviar", [], seen=False)]}
    assert dashboard.build("auto", seen, products, stores, 6, NOW)["view"] == "tracked"
    assert dashboard.build("auto", none_seen, products, stores, 6, NOW)["view"] == "stores"
    assert dashboard.build("auto", None, products, stores, 6, NOW)["view"] == "stores"
    assert dashboard.build("stores", seen, products, stores, 6, NOW)["view"] == "stores"
    assert dashboard.build("tracked", none_seen, products, stores, 6, NOW)["view"] == "tracked"


def test_the_empty_reasons_are_stable_codes():
    stores = [store("coles", "Coles", "coles.com.au")]
    assert dashboard.build("tracked", {"tracked": []}, {}, stores, 6, NOW)["empty"] == "no_tracked"
    assert dashboard.build("tracked", {"tracked": [item("x", [], seen=False)]}, {}, stores, 6, NOW)["empty"] == "none_seen"
    assert dashboard.build("stores", None, {"coles": []}, stores, 6, NOW)["empty"] == "no_products"
    assert dashboard.build("stores", None, {"coles": [row()]}, stores, 6, NOW)["empty"] is None


def test_the_answer_is_plain_json_with_a_title_and_a_time():
    out = dashboard.build("tracked", {"tracked": [item("milk")]}, {}, [], 6, NOW)
    assert (out["title"], out["updated"]) == ("Your tracked items", "2026-12-16T22:40:00+00:00")
    json.dumps(out, allow_nan=False)
    out = dashboard.build("stores", None, {"coles": [row()]}, [store("coles", "Coles", "coles.com.au")], 6, NOW)
    assert out["title"] == "The cheapest at each store"


def test_not_seen_is_cut_to_twelve_and_says_how_many_more():
    payload = {"tracked": [item("seen")] + [item(f"gone{n}", [], seen=False) for n in range(15)]}
    out = dashboard.build("tracked", payload, {}, [], 6, NOW)
    assert (len(out["not_seen"]), out["not_seen_more"]) == (12, 3)


def test_the_number_in_each_store_is_kept_within_its_range():
    stores = [store("coles", "Coles", "coles.com.au")]
    products = {"coles": [row(f"P{n:02d}", 1 + n / 10) for n in range(30)]}
    assert len(dashboard.build("stores", None, products, stores, 99, NOW)["sections"][0]["products"]) == dashboard.MAX_PER
    assert len(dashboard.build("stores", None, products, stores, 0, NOW)["sections"][0]["products"]) == dashboard.MIN_PER


# ---- what is asked of the app ----
class FakeClient:
    def __init__(self, tracked, products):
        self._tracked, self._products = tracked, products
        self.calls = []

    async def tracked_full(self):
        self.calls.append(("tracked",))
        return self._tracked

    async def products(self, store, limit):
        self.calls.append(("products", store, limit))
        await asyncio.sleep(0)
        return self._products.get(store, [])


STORES = [store("coles", "Coles", "coles.com.au", 40), store("p1", "Woolworths - CAT", "woolworths.com.au", 30)]
PRODUCTS = {"coles": [row("Bread", 4.0)], "p1": [row("Milk 2L", 2.8, store="p1", store_name="Woolworths - CAT")]}


def run(view, tracked, per=6):
    client = FakeClient(tracked, PRODUCTS)
    return asyncio.run(dashboard.fetch_and_build(client, STORES, view, per, NOW)), client.calls


def test_the_tracked_view_makes_one_call():
    out, calls = run("tracked", {"tracked": [item("milk")]})
    assert (out["view"], calls) == ("tracked", [("tracked",)])


def test_the_stores_view_asks_each_store_and_never_for_the_tracking_list():
    out, calls = run("stores", {"tracked": [item("milk")]}, per=6)
    assert out["view"] == "stores"
    assert sorted(calls) == [("products", "coles", 32), ("products", "p1", 32)]
    assert [s["title"] for s in out["sections"]] == ["Coles", "Woolworths"]


def test_auto_asks_for_the_stores_only_when_nothing_tracked_is_seen():
    out, calls = run("auto", {"tracked": [item("milk")]})
    assert (out["view"], calls) == ("tracked", [("tracked",)])
    out, calls = run("auto", {"tracked": [item("caviar", [], seen=False)]})
    assert out["view"] == "stores"
    assert calls[0] == ("tracked",) and len(calls) == 3


@pytest.mark.parametrize(("per", "wanted"), [(1, 12), (6, 32), (12, 56), (99, 56), (0, 12)])
def test_how_many_are_asked_for_from_each_store(per, wanted):
    assert dashboard.wanted_from("stores", per) == wanted
    assert wanted <= dashboard.FETCH_MAX


def test_an_unknown_view_means_auto():
    out, _ = run("everything", {"tracked": [item("milk")]})
    assert out["view"] == "tracked"


# ---- the files agree with each other ----
def test_the_card_version_is_the_manifest_version():
    assert json.loads((ROOT / "manifest.json").read_text())["version"] == const.CARD_VERSION


def test_the_card_asks_for_the_command_the_integration_answers():
    source = (ROOT / "frontend" / "grocery-tracker-card.js").read_text()
    assert f"'{const.DOMAIN}/dashboard'" in source
    assert const.CARD_URL == "/grocery_tracker_static/grocery-tracker-card.js"
    assert f"const VERSION = '{const.CARD_VERSION}'" in source


def test_the_manifest_lists_what_the_card_needs():
    manifest = json.loads((ROOT / "manifest.json").read_text())
    assert {"frontend", "http", "websocket_api"} <= set(manifest["dependencies"])
