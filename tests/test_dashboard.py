"""What the dashboard card is given: grouping, ordering, cleaning and the calls made to the app. Nothing here needs Home Assistant."""
from __future__ import annotations

import asyncio
import json
import re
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


def history(*prices, start=1):
    """The app's /tracked/<id>/history answer: one row for each week, newest first."""
    return {"id": "x", "label": "x", "weeks_seen": len(prices), "history": [{"release": f"2026-12-{start + n * 7:02d}", "lowest_price": p, "complete": True} for n, p in reversed(list(enumerate(prices)))]}


# ---- cleaning what came from a web page ----
def test_text_is_one_short_line():
    assert dashboard.text("Line one\nline two\ttab\x00\x07 end") == "Line one line two tab end"
    assert dashboard.text("x" * 200, 10) == "x" * 9 + "\u2026"
    assert (dashboard.text(None), dashboard.text(""), dashboard.text(12.5)) == ("", "", "12.5")


def test_text_is_not_turned_into_html_or_changed_beyond_whitespace():
    nasty = '<img src=x onerror=alert(1)> [a](javascript:x) | *b* https://evil.example'
    assert dashboard.text(nasty, 200) == nasty                     # the card draws text as text, so nothing here needs escaping


@pytest.mark.parametrize("value", ["https://img.example/a.png", "https://img.example/a.png?x=1&y=2", " https://img.example/a.png "])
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
    made = dashboard.tile(row(size="2L", was_price=4.5, prev_price=3.25, unit_price="$1.50 per L", on_special=True, image_box=[500, 250, 750, 500], read_by="ai", catalogue_page=12))
    assert made == {"name": "Milk 2L", "size": "2L", "price": 3.0, "was_price": 4.5, "prev": 3.25, "moved": -0.25, "unit_price": "$1.50 per L", "store": "Coles",
                    "image": "https://img.example/Milk-2L.png", "box": [500, 250, 750, 500], "url": "https://shop.example/p/Milk-2L", "special": True, "under_target": False,
                    "drop": False, "target": None, "sold_out": False, "ai": True, "page": 12}


@pytest.mark.parametrize(
    ("price", "prev", "moved"),
    [(3.0, 3.25, -0.25), (3.49, 3.0, 0.49), (3.0, 3.0, None), (3.0, 3.001, None), (1.5, 1.65, -0.15), (2.0, None, None), (2.0, 0, None), (2.0, "2.5", None), (2.0, True, None)],
)
def test_how_much_a_product_moved_since_last_week(price, prev, moved):
    made = dashboard.tile(row(price=price, **({} if prev is None else {"prev_price": prev})))
    assert made["moved"] == moved
    assert made["prev"] == (dashboard.price(prev) if prev is not None else None)


def test_an_app_that_does_not_send_last_weeks_price_gives_no_movement_and_nothing_breaks():
    made = dashboard.tile(row())
    assert (made["prev"], made["moved"]) == (None, None)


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
    assert [(s["title"], s["meta"], s["count"], s["kind"]) for s in sections] == [("Coles", "40 items", 40, "store"), ("Woolworths", "42 items", 42, "store")]
    assert [t["name"] for t in sections[0]["products"]] == ["Apple Pack", "Bread", "Rice"]            # cheapest first; sold out and free are not shown
    assert [t["name"] for t in sections[1]["products"]] == ["Milk 2L", "Tea", "Honey"]                  # Milk 2L at the same price from both profiles is shown once


def test_a_group_with_nothing_to_buy_is_left_out():
    sections = dashboard.stores_sections([store("a", "A", "a.example"), store("b", "B", "b.example")], {"a": [row("X", 0)], "b": [row("Y", 2)]}, 6)
    assert [s["title"] for s in sections] == ["B"]


def test_equal_prices_are_ordered_by_name():
    sections = dashboard.stores_sections([store("a", "A", "a.example")], {"a": [row("Zebra", 2), row("apple", 2), row("Mango", 2)]}, 6)
    assert [t["name"] for t in sections[0]["products"]] == ["apple", "Mango", "Zebra"]


# ---- one tracked item as a section ----
def mouthwash(**extra):
    """The tracking page's "mouthwash": 52 matches, and the app's cheapest product at each of three stores."""
    best = [row("Listerine 100ml", 2.99, store="cw", store_name="Chemist Warehouse - Mouth Wash", on_special=True, was_price=4.5),
            row("Colgate Plax 250ml", 4.00, store="coles", store_name="Coles"), row("Aldi Mouthwash 500ml", 4.49, store="aldi", store_name="Aldi")]
    matches = best[:1] + [row(f"Chemist Rinse {n}", 3.0 + n / 10, store="cw", store_name="Chemist Warehouse - Mouth Wash") for n in range(4)] + best[1:]
    return item("mouthwash", matches, store_best=best, match_count=52, lowest_price=2.99, on_special=True, price_change=0.0, last_week_lowest=2.99, **extra)


def mix(**extra):
    """The tracking page's "mix": 21 matches, nearly all at Coles. Three stores have it, so a row of one for each store is a row of three."""
    coles = [row(f"Coles Mix {n}", 1.5 + n / 10, prev_price=1.5 + n / 10) for n in range(18)]
    woolworths = row("Woolworths Taco Mix", 2.9, store="w", store_name="Woolworths - CAT")
    aldi = row("Aldi Fajita Mix", 5.99, store="a", store_name="Aldi")
    matches = sorted(coles + [woolworths], key=lambda r: r["price"])
    return item("mix", matches, store_best=[coles[0], woolworths, aldi], match_count=21, lowest_price=1.5, **extra)


def test_a_tracked_item_is_a_section_with_its_name_its_matches_and_one_product_for_each_store_cheapest_first():
    section = dashboard.item_section(mouthwash(), 6, "stores", [])
    assert (section["id"], section["kind"], section["title"], section["meta"], section["count"], section["lowest"]) == ("mouthwash", "tracked", "mouthwash", "52 matches", 52, 2.99)
    assert [(t["store"], t["price"]) for t in section["products"]] == [("Chemist Warehouse - Mouth Wash", 2.99), ("Coles", 4.0), ("Aldi", 4.49)]
    assert section["more"] == 49                                                                  # 52 matches, 3 shown


def test_each_product_says_whether_it_is_the_cheapest_and_how_much_more_the_others_cost():
    products = dashboard.item_section(mouthwash(), 6, "stores", [])["products"]
    assert [(t["cheapest"], t["diff"]) for t in products] == [(True, None), (False, 1.01), (False, 1.5)]
    tie = item("tea", [row("A", 2.0, store="a", store_name="A"), row("B", 2.0, store="b", store_name="B")], lowest_price=2.0)
    assert [(t["cheapest"], t["diff"]) for t in dashboard.item_section(tie, 6, "stores", [])["products"]] == [(True, None), (True, None)]      # a tie: both are the cheapest


def test_the_number_of_products_for_each_item_is_the_limit_asked_for_and_the_cheapest_stay():
    section = dashboard.item_section(mouthwash(), 2, "stores", [])
    assert [t["store"] for t in section["products"]] == ["Chemist Warehouse - Mouth Wash", "Coles"]
    assert section["more"] == 50
    assert len(dashboard.item_section(mouthwash(), 1, "stores", [])["products"]) == 1


def test_the_cheapest_mode_is_simply_the_cheapest_matches_even_from_one_store():
    section = dashboard.item_section(mouthwash(), 4, "cheapest", [])
    assert [(t["store"], t["price"]) for t in section["products"]] == [("Chemist Warehouse - Mouth Wash", 2.99), ("Chemist Warehouse - Mouth Wash", 3.0),
                                                                       ("Chemist Warehouse - Mouth Wash", 3.1), ("Chemist Warehouse - Mouth Wash", 3.2)]
    assert [t["diff"] for t in section["products"]] == [None, 0.01, 0.11, 0.21]


# ---- the mixed row: every store, then the next cheapest ----
def test_the_default_is_mixed_and_it_is_a_known_mode():
    assert dashboard.DEFAULT_MODE == "mixed" and dashboard.MODES == ("mixed", "stores", "cheapest")
    assert dashboard.DEFAULT_MATCHES == 8


def test_a_keyword_with_21_matches_in_3_stores_is_a_row_of_eight_not_three():
    section = dashboard.item_section(mix(), 8, "mixed", [])
    prices = [t["price"] for t in section["products"]]
    assert len(prices) == 8 and prices == sorted(prices)                                          # in price order
    stores = {t["store"] for t in section["products"]}
    assert stores == {"Coles", "Woolworths - CAT", "Aldi"}                                         # and every store is in it, even Aldi at $5.99
    assert section["more"] == 13                                                                    # 21 matches, 8 shown
    assert [t["cheapest"] for t in section["products"]].count(True) == 1


def test_every_store_is_in_the_row_even_when_the_stores_cheapest_is_dearer_than_the_cheapest_few():
    best = {t["store"]: t for t in dashboard.item_section(mix(), 4, "mixed", [])["products"]}
    assert "Aldi" in best and best["Aldi"]["price"] == 5.99


def test_when_there_are_more_stores_than_places_in_the_row_it_is_the_cheapest_stores():
    many = item("x", [row(f"P{n}", 1 + n, store=f"s{n}", store_name=f"Store {n}") for n in range(6)], store_best=[row(f"P{n}", 1 + n, store=f"s{n}", store_name=f"Store {n}") for n in range(6)],
                match_count=6, lowest_price=1.0)
    assert [t["store"] for t in dashboard.item_section(many, 3, "mixed", [])["products"]] == ["Store 0", "Store 1", "Store 2"]


def test_a_product_in_both_the_per_store_list_and_the_matches_is_shown_once():
    section = dashboard.item_section(mix(), 20, "mixed", [])
    names = [t["name"] for t in section["products"]]
    assert len(names) == len(set(names)) == 20


def test_a_row_is_not_longer_than_the_products_there_are():
    section = dashboard.item_section(item("tea", [row("Tea", 3.0)], store_best=[row("Tea", 3.0)], match_count=1), 8, "mixed", [])
    assert len(section["products"]) == 1 and section["more"] == 0


def test_mixed_works_with_an_app_that_has_no_per_store_list():
    old = mix()
    old.pop("store_best")
    old["by_store"] = [{"store": "a", "store_name": "Aldi", "lowest_price": 5.99, "name": "Aldi Fajita Mix"}]
    products = dashboard.item_section(old, 5, "mixed", [])["products"]
    assert "Aldi" in {t["store"] for t in products}                                                # from the by-store prices: a price and no photo
    assert [t["image"] is None for t in products if t["store"] == "Aldi"] == [True]
    assert len(products) == 5


def test_the_products_in_a_row_carry_how_much_each_moved_since_last_week():
    rows = [row("Up", 3.49, prev_price=3.0), row("Down", 1.5, prev_price=1.65, store="b", store_name="B"), row("Same", 2.0, prev_price=2.0, store="c", store_name="C"),
            row("Unknown", 2.5, store="d", store_name="D")]
    section = dashboard.item_section(item("x", rows, store_best=rows, match_count=4, lowest_price=1.5), 8, "mixed", [])
    assert {t["name"]: t["moved"] for t in section["products"]} == {"Up": 0.49, "Down": -0.15, "Same": None, "Unknown": None}


def test_without_the_apps_per_store_list_it_is_worked_out_from_the_matches_it_did_send():
    old = mouthwash()
    old.pop("store_best")
    section = dashboard.item_section(old, 6, "stores", [])
    assert [(t["store"], t["name"]) for t in section["products"]] == [("Chemist Warehouse - Mouth Wash", "Listerine 100ml"), ("Coles", "Colgate Plax 250ml"), ("Aldi", "Aldi Mouthwash 500ml")]
    assert all(t["image"] for t in section["products"])


def test_a_store_that_only_the_by_store_prices_know_is_still_there_with_a_price_and_no_photo():
    old = item("mix", [row(f"Mix {n}", 1.0 + n / 100, store="coles", store_name="Coles") for n in range(25)], match_count=40, lowest_price=1.0,
               by_store=[{"store": "coles", "store_name": "Coles", "lowest_price": 1.0}, {"store": "aldi", "store_name": "Aldi", "lowest_price": 5.99, "name": "Aldi Mix 1kg", "unit_price": "$14.98 per 1 kg",
                                                                                                "on_special": True}])
    products = dashboard.item_section(old, 6, "stores", [])["products"]
    assert [(t["store"], t["price"], t["name"]) for t in products] == [("Coles", 1.0, "Mix 0"), ("Aldi", 5.99, "Aldi Mix 1kg")]
    assert (products[1]["image"], products[1]["url"], products[1]["unit_price"], products[1]["special"]) == (None, None, "$14.98 per 1 kg", True)


def test_a_store_that_is_only_in_the_apps_per_store_list_is_there_with_its_photo_and_link():
    """A keyword with many cheap matches at one store: the app's list of the cheapest matches stops after 25 and never reaches the other stores. Its per-store list does."""
    cheap = [row(f"Coles Mix {n}", 1.0 + n / 100) for n in range(25)]
    dear = row("Aldi Mix 1kg", 5.99, store="aldi", store_name="Aldi", image="https://img.example/aldi.png", url="https://shop.example/aldi")
    mixed = item("mix", cheap, match_count=40, store_best=[cheap[0], dear], lowest_price=1.0, by_store=[])
    products = dashboard.item_section(mixed, 6, "stores", [])["products"]
    assert [(t["store"], t["price"], t["image"], t["url"]) for t in products] == [("Coles", 1.0, "https://img.example/Coles-Mix-0.png", "https://shop.example/p/Coles-Mix-0"),
                                                                                  ("Aldi", 5.99, "https://img.example/aldi.png", "https://shop.example/aldi")]


def test_a_product_that_is_sold_out_is_still_shown_in_the_tracked_view_and_marked():
    section = dashboard.item_section(item("milk", [row("Milk", 2.0, available=False)], lowest_price=2.0, store_best=[row("Milk", 2.0, available=False)]), 6, "stores", [])
    assert [(t["name"], t["sold_out"]) for t in section["products"]] == [("Milk", True)]


def test_a_section_says_what_is_special_and_under_target_about_the_item():
    section = dashboard.item_section(item("milk", [row()], on_special=True, below_target=True, target_price=3.5), 6, "stores", [])
    assert (section["special"], section["under_target"], section["target"]) == (True, True, 3.5)
    plain = dashboard.item_section(item("milk"), 6, "stores", [])
    assert (plain["special"], plain["under_target"], plain["target"]) == (False, False, None)


def test_one_match_is_a_match_not_matches():
    assert dashboard.item_section(item("milk", [row()], match_count=1), 6, "stores", [])["meta"] == "1 match"
    assert dashboard.item_section(item("milk", [row()], match_count=None), 6, "stores", [])["meta"] == "1 match"            # counted from the matches when the app does not say


# ---- what changed since last week (the item as a whole, as the Tracking page says it) ----
@pytest.mark.parametrize(
    ("fields", "expected"),
    [({"price_change": -0.15, "last_week_lowest": 1.65}, {"kind": "down", "amount": 0.15, "was": 1.65}),
     ({"price_change": 0.49, "last_week_lowest": 3.0}, {"kind": "up", "amount": 0.49, "was": 3.0}),
     ({"price_change": 0.0, "last_week_lowest": 2.99}, {"kind": "same", "amount": None, "was": 2.99}),
     ({"price_change": 0.001, "last_week_lowest": 2.99}, {"kind": "same", "amount": None, "was": 2.99}),
     ({"new_this_week": True, "price_change": None}, {"kind": "new", "amount": None, "was": None}),
     ({"price_change": None, "last_week_lowest": None}, None), ({"price_change": -1.0, "last_week_lowest": None}, None), ({"price_change": "x", "last_week_lowest": 2.0}, None)],
)
def test_the_change_since_last_week_as_the_tracking_page_says_it(fields, expected):
    assert dashboard.change_of(item("milk", **fields)) == expected


# ---- the history (asked for only when a card wants it) ----
def test_the_history_is_the_last_weeks_lowest_prices_oldest_first():
    assert dashboard.history_points(history(3.0, 2.8, 2.5, 2.9)) == [3.0, 2.8, 2.5, 2.9]
    shuffled = {"history": [{"release": "2026-12-09", "lowest_price": 2.0}, {"release": "2026-12-23", "lowest_price": 4.0}, {"release": "2026-12-16", "lowest_price": 3.0}]}
    assert dashboard.history_points(shuffled) == [2.0, 3.0, 4.0]                                  # in date order whatever order it came in


def test_only_the_last_eight_weeks_and_never_a_bad_price():
    assert dashboard.history_points(history(*range(1, 13))) == [5.0, 6.0, 7.0, 8.0, 9.0, 10.0, 11.0, 12.0]
    mixed = {"history": [{"release": f"2026-12-{n:02d}", "lowest_price": p} for n, p in ((1, 2.0), (2, None), (3, "x"), (4, 0), (5, 3.0), (6, True), (7, 4.0))]}
    assert dashboard.history_points(mixed) == [2.0, 3.0, 4.0]


@pytest.mark.parametrize("response", [None, {}, {"history": None}, {"history": "x"}, {"history": [1, "a", None]}, history(2.0), history(), {"history": [{"release": "2026-12-01", "lowest_price": 2.0}, {}]}])
def test_less_than_two_weeks_or_nonsense_is_no_history(response):
    assert dashboard.history_points(response) == []


# ---- the tracked view ----
def tracked_payload():
    return {"tracked": [
        item("bread", [row("Bread", 4.0)], on_special=True),
        mouthwash(),
        item("eggs", [row("Eggs", 5.0)], price_change=-0.5, last_week_lowest=5.5),
        item("milk", [row("Milk Cheap", 2.0, store_name="Aldi", store="aldi")], on_special=True, below_target=True, target_price=2.5),
        item("tea", [row("Tea", 3.0)]),
        item("caviar", [], seen=False),
    ]}


def test_tracked_items_come_in_the_order_of_the_tracking_page():
    sections, not_seen, counts, hidden = dashboard.tracked_sections(tracked_payload(), 6, "stores", 10)
    assert [s["title"] for s in sections] == ["milk", "eggs", "bread", "mouthwash", "tea"]         # under target, a price drop, specials (A to Z), then the rest
    assert (not_seen, hidden, counts) == (["caviar"], 0, {"tracked": 6, "seen": 5, "on_special": 3, "under_target": 1})


def test_only_as_many_items_as_asked_are_drawn_and_it_says_how_many_are_not():
    sections, _, counts, hidden = dashboard.tracked_sections(tracked_payload(), 6, "stores", 2)
    assert ([s["title"] for s in sections], hidden, counts["seen"]) == (["milk", "eggs"], 3, 5)
    assert len(dashboard.tracked_sections(tracked_payload(), 6, "stores", 999)[0]) == 5          # and the number is kept in range
    assert len(dashboard.tracked_sections(tracked_payload(), 6, "stores", 0)[0]) == 1


def test_an_item_seen_but_with_nothing_to_show_counts_as_not_seen():
    sections, not_seen, counts, _ = dashboard.tracked_sections({"tracked": [item("odd", [], seen=True), item("milk")]}, 6, "stores", 10)
    assert ([s["title"] for s in sections], not_seen, counts["seen"]) == (["milk"], ["odd"], 1)


def test_a_section_gets_the_history_of_its_own_item_and_none_for_the_others():
    sections, *_ = dashboard.tracked_sections(tracked_payload(), 6, "stores", 10, {"milk": [3.0, 2.5, 2.0], "bread": [4.0, 4.0]})
    assert {s["id"]: s["history"] for s in sections} == {"milk": [3.0, 2.5, 2.0], "eggs": [], "bread": [4.0, 4.0], "mouthwash": [], "tea": []}


@pytest.mark.parametrize("payload", [None, {}, {"tracked": None}, {"tracked": "x"}, {"tracked": [1, "a", None, {}]}])
def test_nonsense_from_the_app_gives_nothing_not_an_error(payload):
    assert dashboard.tracked_sections(payload, 6, "stores", 10)[0] == []


def test_a_mode_that_is_not_known_is_the_default_and_the_limits_are_kept_in_range():
    assert dashboard.item_section(mouthwash(), 6, "mixed", [])["products"] == dashboard.tracked_sections({"tracked": [mouthwash()]}, 6, "nonsense", 10)[0][0]["products"]
    assert len(dashboard.tracked_sections({"tracked": [mouthwash()]}, 99, "stores", 10)[0][0]["products"]) == 3          # only three stores have it
    assert len(dashboard.tracked_sections({"tracked": [mouthwash()]}, 0, "cheapest", 10)[0][0]["products"]) == 1
    assert len(dashboard.tracked_sections({"tracked": [mix()]}, 99, "mixed", 10)[0][0]["products"]) == dashboard.MAX_MATCHES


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


def test_the_answer_is_plain_json_with_a_title_a_time_and_the_items_left_out():
    out = dashboard.build("tracked", tracked_payload(), {}, [], 6, NOW, items=2, histories={"milk": [3.0, 2.0]})
    assert (out["title"], out["updated"], out["more_items"]) == ("Your tracked items", "2026-12-16T22:40:00+00:00", 3)
    json.dumps(out, allow_nan=False)
    assert out["sections"][0]["history"] == [3.0, 2.0]
    out = dashboard.build("stores", None, {"coles": [row()]}, [store("coles", "Coles", "coles.com.au")], 6, NOW)
    assert (out["title"], out["more_items"]) == ("The cheapest at each store", 0)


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
    def __init__(self, tracked, products, histories=None, fail=()):
        self._tracked, self._products, self._histories, self._fail = tracked, products, histories or {}, set(fail)
        self.calls = []
        self.running = self.peak = 0

    async def tracked_full(self):
        self.calls.append(("tracked",))
        return self._tracked

    async def products(self, store, limit):
        self.calls.append(("products", store, limit))
        await asyncio.sleep(0)
        return self._products.get(store, [])

    async def history(self, item_id):
        self.calls.append(("history", item_id))
        self.running += 1
        self.peak = max(self.peak, self.running)
        try:
            await asyncio.sleep(0.01)
            if item_id in self._fail:
                raise RuntimeError("boom")
            return self._histories.get(item_id, {})
        finally:
            self.running -= 1


STORES = [store("coles", "Coles", "coles.com.au", 40), store("p1", "Woolworths - CAT", "woolworths.com.au", 30)]
PRODUCTS = {"coles": [row("Bread", 4.0)], "p1": [row("Milk 2L", 2.8, store="p1", store_name="Woolworths - CAT")]}


async def run(view, tracked, per=6, histories=None, fail=(), **options):
    client = FakeClient(tracked, PRODUCTS, histories, fail)
    return await dashboard.fetch_and_build(client, STORES, view, per, NOW, **options), client


async def test_the_tracked_view_asks_for_the_list_only_and_not_for_any_history_unless_asked():
    out, client = await run("tracked", tracked_payload(), items=3)
    assert out["view"] == "tracked"
    assert client.calls == [("tracked",)]
    assert all(s["history"] == [] for s in out["sections"])


async def test_history_asked_for_is_one_call_for_each_item_it_shows_and_no_more():
    out, client = await run("tracked", tracked_payload(), histories={"milk": history(3.0, 2.5, 2.0)}, items=3, history=True)
    assert client.calls[0] == ("tracked",)
    assert sorted(c for c in client.calls[1:]) == [("history", "bread"), ("history", "eggs"), ("history", "milk")]               # the three shown, not the six tracked
    assert out["sections"][0]["history"] == [3.0, 2.5, 2.0]
    assert out["sections"][1]["history"] == []                                                                                     # an item with no history answer


async def test_history_is_asked_for_a_few_items_at_a_time_not_all_at_once():
    payload = {"tracked": [item(f"item{n:02d}", [row(f"P{n}", 1 + n)]) for n in range(20)]}
    out, client = await run("tracked", payload, items=20, history=True)
    assert len([c for c in client.calls if c[0] == "history"]) == 20
    assert client.peak == dashboard.HISTORY_PARALLEL


async def test_a_history_that_fails_is_left_out_and_the_card_still_gets_everything_else():
    out, client = await run("tracked", tracked_payload(), histories={"milk": history(3.0, 2.0), "eggs": history(5.0, 5.5)}, fail=("eggs", "tea"), items=10, history=True)
    assert {s["id"]: s["history"] for s in out["sections"]}["milk"] == [3.0, 2.0]
    assert {s["id"]: s["history"] for s in out["sections"]}["eggs"] == []
    assert len(out["sections"]) == 5


async def test_the_stores_view_asks_each_store_and_never_for_the_tracking_list_or_history():
    out, client = await run("stores", tracked_payload(), per=6, history=True)
    assert out["view"] == "stores"
    assert sorted(client.calls) == [("products", "coles", 32), ("products", "p1", 32)]
    assert [s["title"] for s in out["sections"]] == ["Coles", "Woolworths"]


async def test_auto_asks_for_the_stores_only_when_nothing_tracked_is_seen():
    out, client = await run("auto", {"tracked": [item("milk")]})
    assert out["view"] == "tracked" and client.calls == [("tracked",)]
    out, client = await run("auto", {"tracked": [item("caviar", [], seen=False)]})
    assert out["view"] == "stores"
    assert client.calls[0] == ("tracked",) and len(client.calls) == 3


async def test_the_options_reach_the_answer_and_mixed_is_the_default():
    out, _ = await run("tracked", {"tracked": [mouthwash()]}, matches=2, mode="cheapest", items=1)
    assert [t["price"] for t in out["sections"][0]["products"]] == [2.99, 3.0]
    out, _ = await run("tracked", {"tracked": [mix()]})
    assert len(out["sections"][0]["products"]) == 8 and {t["store"] for t in out["sections"][0]["products"]} == {"Coles", "Woolworths - CAT", "Aldi"}


@pytest.mark.parametrize(("per", "wanted"), [(1, 12), (6, 32), (12, 56), (99, 56), (0, 12)])
def test_how_many_are_asked_for_from_each_store(per, wanted):
    assert dashboard.wanted_from("stores", per) == wanted
    assert wanted <= dashboard.FETCH_MAX


async def test_an_unknown_view_means_auto():
    out, _ = await run("everything", {"tracked": [item("milk")]})
    assert out["view"] == "tracked"


# ---- the files agree with each other ----
def test_the_card_version_is_the_manifest_version():
    assert json.loads((ROOT / "manifest.json").read_text())["version"] == const.CARD_VERSION


def test_the_card_asks_for_the_command_the_integration_answers_with_the_options_it_accepts():
    source = (ROOT / "frontend" / "grocery-tracker-card.js").read_text()
    assert f"'{const.DOMAIN}/dashboard'" in source
    assert const.CARD_URL == "/grocery_tracker_static/grocery-tracker-card.js"
    assert f"const VERSION = '{const.CARD_VERSION}'" in source
    asked = source[source.index("callWS"):source.index("callWS") + 400]
    for option in ("view", "per", "matches", "mode", "items"):
        assert re.search(rf"\b{option}\b", asked), option
    assert "history" not in asked                                                                  # the card draws no history, so it does not ask for one


def test_the_card_and_the_integration_agree_on_the_modes_and_the_limits():
    source = (ROOT / "frontend" / "grocery-tracker-card.js").read_text()
    assert re.search(r"const MODES = \['mixed', 'stores', 'cheapest'\];", source)
    assert f"matches: {dashboard.DEFAULT_MATCHES}," in source and f"match_mode: '{dashboard.DEFAULT_MODE}'" in source
    for setting, high in (("matches", dashboard.MAX_MATCHES), ("max_items", dashboard.MAX_ITEMS), ("per", dashboard.MAX_PER)):
        assert f"whole(c.{setting}, 1, {high}," in source, setting


def test_the_manifest_lists_what_the_card_needs():
    manifest = json.loads((ROOT / "manifest.json").read_text())
    assert {"frontend", "http", "websocket_api"} <= set(manifest["dependencies"])
