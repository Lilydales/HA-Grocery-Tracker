"""Turning the app's JSON into values. These need no Home Assistant."""
from __future__ import annotations

from custom_components.grocery_tracker import models


def test_basket_values_from_real_app_output(snapshot_data):
    data = snapshot_data
    assert models.basket_total(data) == 12.97
    assert models.best_single_store(data) == "Coles"
    assert models.basket_savings(data) == 0.0
    attrs = models.basket_attributes(data)
    assert attrs["not_seen"] == ["caviar"]
    assert [s["store"] for s in attrs["per_store"]] == ["Coles", "Chemist Warehouse - Mouth Wash"]
    assert attrs["per_store"][1]["complete"] is False and "missing" not in attrs["per_store"][1]


def test_an_empty_basket_has_no_total_and_no_savings():
    data = {"basket": {"items": 2, "priced_items": 0, "cheapest_total": 0, "best_single_store": None,
                       "best_single_store_name": None, "savings_vs_best_single_store": None}}
    assert models.basket_total(data) is None
    assert models.basket_savings(data) is None
    assert models.best_single_store(data) is None
    assert models.basket_total({}) is None                               # an answer with nothing in it must not raise


def test_tracked_summary_and_items(snapshot_data):
    assert models.tracked_count(snapshot_data) == 5
    assert models.tracked_summary(snapshot_data, "on_special") == snapshot_data["tracked"]["summary"]["on_special"]
    assert models.tracked_summary(snapshot_data, "nonsense") == 0
    item = snapshot_data["tracked"]["tracked"][0]
    assert models.find_item(snapshot_data, item["id"]) is item
    assert models.find_item(snapshot_data, "gone") is None


def test_an_unseen_item_has_no_price_and_a_seen_one_does(snapshot_data):
    items = {i["label"]: i for i in models.tracked_items(snapshot_data)}
    assert models.item_price(items["caviar"]) is None
    assert models.item_price(items["mouthwash -60ml"]) == 3.49
    assert models.item_price({"seen": True, "lowest_price": True}) is None   # a boolean is not a price


def test_item_attributes_are_compact_and_named_for_people(snapshot_data):
    item = next(i for i in models.tracked_items(snapshot_data) if i["label"] == "mouthwash -60ml")
    attrs = models.item_attributes(item)
    assert attrs["cheapest_store"] == "Coles" and attrs["cheapest_product"] == "Listerine Cool Mint Mouthwash 500mL"
    assert attrs["below_target"] is True and attrs["target_price"] == 3.5 and attrs["quantity"] == 1
    assert attrs["store_filter"] == "coles"
    assert attrs["by_store"] == [{"store": "Coles", "price": 3.49, "on_special": True, "partial": False}]
    assert set(attrs).isdisjoint({"id", "kind"})


def test_an_item_with_no_store_filter_says_any(snapshot_data):
    item = next(i for i in models.tracked_items(snapshot_data) if i["label"] == "almond milk")
    assert models.item_attributes(item)["store_filter"] == "any"


def test_alert_counts_prefer_the_alerts_answer_and_ignore_info(snapshot_data):
    snapshot_data["alerts"]["counts"] = {"error": 1, "warning": 2, "info": 5}
    snapshot_data["alerts"]["alerts"] = [{"severity": "error", "store": None, "title": "Saving is failing", "detail": "x", "action": "settings"}]
    assert models.alert_total(snapshot_data) == 3
    attrs = models.alert_attributes(snapshot_data)
    assert attrs["alerts"] == [{"severity": "error", "store": None, "title": "Saving is failing", "detail": "x"}]
    assert attrs["info"] == 5


def test_a_long_alert_list_is_cut_so_the_state_stays_small(snapshot_data):
    snapshot_data["alerts"]["alerts"] = [{"severity": "warning", "title": f"a{i}"} for i in range(100)]
    assert len(models.alert_attributes(snapshot_data)["alerts"]) == 25


def test_stores_and_their_state(snapshot_data):
    store = models.stores(snapshot_data)[0]
    assert models.store_state(store) == "idle"
    assert models.store_state({"state": "something new"}) is None            # an unknown state shows as unknown, not an error
    assert models.find_store(snapshot_data, "coles") is store
    assert models.store_attributes(store)["failure_limit"] == 5


def test_garbage_in_never_raises():
    for junk in ({}, {"status": None, "tracked": [], "basket": "x", "alerts": 3}):
        assert models.tracked_items(junk) == []
        assert models.stores(junk) == []
        assert models.collecting_now(junk) == []
        assert models.alert_total(junk) == 0
        assert models.problem(junk) is False
        assert models.basket_attributes(junk)["per_store"] == []
