"""The websocket command the dashboard card uses, through a real Home Assistant test instance, and the client calls behind it."""
from __future__ import annotations

import pytest
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.grocery_tracker.api import AppTooOld, GroceryTrackerClient
from custom_components.grocery_tracker.const import DOMAIN

from .conftest import API, TOKEN, URL, mock_app


def row(name, price, store="coles", store_name="Coles", **extra):
    return {"store": store, "store_name": store_name, "id": name.lower(), "name": name, "price": price, "was_price": None, "on_special": False, "available": None,
            "url": f"https://shop.example/{name.lower()}", "image": f"https://img.example/{name.lower()}.png", **extra}


def item(label, best, count, **extra):
    return {"id": label, "label": label, "seen": True, "matches": best, "store_best": best, "match_count": count, "by_store": [], "on_special": False, "below_target": False,
            "target_price": None, "lowest_price": best[0]["price"], "price_change": -0.5, "last_week_lowest": 4.0, "new_this_week": False, **extra}


MOUTHWASH = [row("Listerine", 3.5, "cw", "Chemist Warehouse", prev_price=4.0), row("Colgate", 4.0)]
TRACKED = {"tracked": [item("mouthwash", MOUTHWASH, 52, matches=MOUTHWASH + [row(f"Rinse {n}", 4.1 + n / 10, "cw", "Chemist Warehouse") for n in range(10)]),
                       item("milk", [row("Milk", 2.0)], 9, price_change=0.0, last_week_lowest=2.0)],
           "summary": {"on_special": 0, "below_target": 0, "not_seen": 0}}
PRODUCTS = {"products": [row("Milk 2L", 2.8), row("Tea Bags", 3.5, was_price=4.5, on_special=True)]}
HISTORY = {"id": "mouthwash", "label": "mouthwash", "weeks_seen": 3, "history": [{"release": "2026-12-16", "lowest_price": 3.5}, {"release": "2026-12-09", "lowest_price": 4.0},
                                                                              {"release": "2026-12-02", "lowest_price": 4.2}]}


async def start(hass, entry: MockConfigEntry, aioclient_mock, snapshot_data, *, tracked=None, history=None) -> None:
    mock_app(aioclient_mock, {**snapshot_data, "tracked": tracked if tracked is not None else TRACKED})
    aioclient_mock.get(f"{API}/products", json=PRODUCTS)
    one_week = {"id": "milk", "history": [{"release": "2026-12-16", "lowest_price": 2.0}]}                      # one week is not a history
    aioclient_mock.get(f"{API}/tracked/mouthwash/history", **({"json": HISTORY} if history is None else history))
    aioclient_mock.get(f"{API}/tracked/milk/history", **({"json": one_week} if history is None else history))
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    aioclient_mock.mock_calls.clear()


def asked(aioclient_mock, part):
    return [c for c in aioclient_mock.mock_calls if part in c[1].path]


async def ask(hass_ws_client, hass, **fields):
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": f"{DOMAIN}/dashboard", **fields})
    return await client.receive_json()


async def test_the_tracked_view_is_a_section_for_each_item_with_its_matches_and_a_row_of_products(hass, hass_ws_client, aioclient_mock, entry, snapshot_data):
    await start(hass, entry, aioclient_mock, snapshot_data)
    reply = await ask(hass_ws_client, hass, view="tracked")
    assert reply["success"]
    result = reply["result"]
    assert (result["view"], result["title"], result["version"]) == ("tracked", "Your tracked items", snapshot_data["status"]["version"])
    first = result["sections"][0]
    assert (first["title"], first["meta"], first["change"]["kind"]) == ("mouthwash", "52 matches", "down")
    assert len(first["products"]) == 8                                                       # the default row is mixed: both stores, then the next cheapest
    assert [(t["store"], t["price"]) for t in first["products"][:2]] == [("Chemist Warehouse", 3.5), ("Coles", 4.0)]
    assert first["products"][0]["moved"] == -0.5 and first["products"][0]["cheapest"] is True and first["products"][1]["diff"] == 0.5
    assert first["more"] == 44


async def test_the_full_tracking_list_is_asked_for_and_no_history_unless_it_is_asked_for(hass, hass_ws_client, aioclient_mock, entry, snapshot_data):
    await start(hass, entry, aioclient_mock, snapshot_data)
    reply = await ask(hass_ws_client, hass, view="tracked")
    tracked = asked(aioclient_mock, "/tracked")
    assert len(tracked) == 1 and tracked[0][1].path == "/api/v1/tracked" and "compact" not in tracked[0][1].query
    assert not asked(aioclient_mock, "/history") and not asked(aioclient_mock, "/products")
    assert all(s["history"] == [] for s in reply["result"]["sections"])


async def test_history_asked_for_is_one_call_for_each_item_shown(hass, hass_ws_client, aioclient_mock, entry, snapshot_data):
    await start(hass, entry, aioclient_mock, snapshot_data)
    reply = await ask(hass_ws_client, hass, view="tracked", history=True, items=1)
    assert reply["success"] and reply["result"]["sections"][0]["history"] == [4.2, 4.0, 3.5]
    assert [c[1].path for c in asked(aioclient_mock, "/history")] == ["/api/v1/tracked/mouthwash/history"]                  # the one item shown, not both


async def test_a_history_that_cannot_be_read_does_not_stop_the_card(hass, hass_ws_client, aioclient_mock, entry, snapshot_data):
    await start(hass, entry, aioclient_mock, snapshot_data, history={"status": 500, "json": {"error": "x"}})
    reply = await ask(hass_ws_client, hass, view="tracked", history=True)
    assert reply["success"] and [s["title"] for s in reply["result"]["sections"]] == ["mouthwash", "milk"]
    assert all(s["history"] == [] for s in reply["result"]["sections"])


async def test_the_options_reach_the_answer(hass, hass_ws_client, aioclient_mock, entry, snapshot_data):
    await start(hass, entry, aioclient_mock, snapshot_data)
    reply = await ask(hass_ws_client, hass, view="tracked", matches=1, mode="cheapest", items=1)
    result = reply["result"]
    assert [s["title"] for s in result["sections"]] == ["mouthwash"] and result["more_items"] == 1
    assert [t["price"] for t in result["sections"][0]["products"]] == [3.5]
    reply = await ask(hass_ws_client, hass, view="tracked", matches=3, mode="stores")
    assert [t["store"] for t in reply["result"]["sections"][0]["products"]] == ["Chemist Warehouse", "Coles"]               # one for each store, and no more than there are stores


async def test_the_stores_view_answers_with_each_stores_cheapest_products(hass, hass_ws_client, aioclient_mock, entry, snapshot_data):
    await start(hass, entry, aioclient_mock, snapshot_data)
    reply = await ask(hass_ws_client, hass, view="stores", per=6)
    assert reply["success"]
    result = reply["result"]
    assert result["view"] == "stores" and result["title"] == "The cheapest at each store"
    assert result["sections"] and [t["name"] for t in result["sections"][0]["products"]] == ["Milk 2L", "Tea Bags"]
    calls = asked(aioclient_mock, "/products")
    assert calls and all(c[1].query["sort"] == "price" and c[1].query["limit"] == "32" for c in calls)
    assert not asked(aioclient_mock, "/history")


async def test_a_second_ask_within_a_minute_does_not_ask_the_app_again_and_another_setting_is_another_answer(hass, hass_ws_client, aioclient_mock, entry, snapshot_data):
    await start(hass, entry, aioclient_mock, snapshot_data)
    await ask(hass_ws_client, hass, view="tracked")
    count = len(aioclient_mock.mock_calls)
    await ask(hass_ws_client, hass, view="tracked")
    assert len(aioclient_mock.mock_calls) == count
    await ask(hass_ws_client, hass, view="tracked", matches=2)
    assert len(aioclient_mock.mock_calls) > count


async def test_only_the_view_is_needed_and_the_rest_have_defaults(hass, hass_ws_client, aioclient_mock, entry, snapshot_data):
    await start(hass, entry, aioclient_mock, snapshot_data)
    reply = await ask(hass_ws_client, hass)
    assert reply["success"] and reply["result"]["view"] == "tracked"                                                       # automatic: something tracked is on the lists


async def test_a_card_of_the_last_version_that_asks_for_history_and_the_old_modes_still_works(hass, hass_ws_client, aioclient_mock, entry, snapshot_data):
    await start(hass, entry, aioclient_mock, snapshot_data)
    reply = await ask(hass_ws_client, hass, view="tracked", per=6, matches=6, mode="stores", items=10, history=True)
    assert reply["success"] and reply["result"]["sections"][0]["history"] == [4.2, 4.0, 3.5]


@pytest.mark.parametrize(
    ("status", "code"),
    [(401, "auth_failed"), (403, "api_disabled"), (404, "app_too_old"), (500, "cannot_connect")],
)
async def test_each_way_the_app_can_fail_becomes_its_own_error(hass, hass_ws_client, aioclient_mock, entry, snapshot_data, status, code):
    await start(hass, entry, aioclient_mock, snapshot_data)
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{API}/tracked", status=status, json={"error": "x"})
    reply = await ask(hass_ws_client, hass, view="tracked")
    assert not reply["success"] and reply["error"]["code"] == code and reply["error"]["message"]


async def test_without_the_integration_set_up_it_says_so(hass, hass_ws_client):
    from custom_components.grocery_tracker import dashboard_ws

    dashboard_ws.async_register(hass)
    reply = await ask(hass_ws_client, hass)
    assert not reply["success"] and reply["error"]["code"] == "not_found"


@pytest.mark.parametrize("fields", [{"view": "everything"}, {"per": 0}, {"per": 99}, {"matches": 0}, {"matches": 21}, {"items": 0}, {"items": 31}, {"mode": "x"}, {"history": "yes please"}])
async def test_a_value_that_is_not_allowed_is_refused(hass, hass_ws_client, aioclient_mock, entry, snapshot_data, fields):
    await start(hass, entry, aioclient_mock, snapshot_data)
    reply = await ask(hass_ws_client, hass, **fields)
    assert not reply["success"] and reply["error"]["code"] == "invalid_format"


async def test_twenty_products_for_each_item_is_allowed(hass, hass_ws_client, aioclient_mock, entry, snapshot_data):
    await start(hass, entry, aioclient_mock, snapshot_data)
    reply = await ask(hass_ws_client, hass, view="tracked", matches=20, mode="mixed")
    assert reply["success"] and len(reply["result"]["sections"][0]["products"]) == 12                                      # as many as there are


# ---- the client ----
async def test_the_history_call_names_the_item_safely(hass, aioclient_mock):
    aioclient_mock.get(f"{API}/tracked/a%2Fb%20c%3Fx/history", json=HISTORY)
    client = GroceryTrackerClient(async_get_clientsession(hass), URL, TOKEN)
    assert (await client.history("a/b c?x"))["weeks_seen"] == 3
    assert aioclient_mock.mock_calls[0][1].raw_path == "/api/v1/tracked/a%2Fb%20c%3Fx/history"
    assert aioclient_mock.mock_calls[0][3]["Authorization"] == f"Bearer {TOKEN}"


async def test_the_history_call_of_an_older_app_is_the_too_old_error(hass, aioclient_mock):
    aioclient_mock.get(f"{API}/tracked/x/history", status=404, json={"error": "not_found"})
    with pytest.raises(AppTooOld):
        await GroceryTrackerClient(async_get_clientsession(hass), URL, TOKEN).history("x")
