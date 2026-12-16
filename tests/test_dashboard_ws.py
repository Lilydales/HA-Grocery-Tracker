"""The websocket command the dashboard card uses, through a real Home Assistant test instance."""
from __future__ import annotations

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.grocery_tracker.const import DOMAIN

from .conftest import API, mock_app

PRODUCTS = {"products": [
    {"store": "x", "store_name": "Shop", "id": "milk", "name": "Milk 2L", "price": 2.8, "was_price": None, "on_special": False, "available": None,
     "url": "https://shop.example/milk", "image": "https://img.example/milk.png"},
    {"store": "x", "store_name": "Shop", "id": "tea", "name": "Tea Bags", "price": 3.5, "was_price": 4.5, "on_special": True, "available": None, "url": None, "image": None},
]}


async def start(hass, entry: MockConfigEntry, aioclient_mock, snapshot_data, **products) -> None:
    mock_app(aioclient_mock, snapshot_data)
    aioclient_mock.get(f"{API}/products", **({"json": PRODUCTS} | products))
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def ask(hass_ws_client, hass, **fields):
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": f"{DOMAIN}/dashboard", **fields})
    return await client.receive_json()


async def test_the_stores_view_answers_with_each_stores_cheapest_products(hass, hass_ws_client, aioclient_mock, entry, snapshot_data):
    await start(hass, entry, aioclient_mock, snapshot_data)
    reply = await ask(hass_ws_client, hass, view="stores", per=6)
    assert reply["success"]
    result = reply["result"]
    assert result["view"] == "stores" and result["title"] == "The cheapest at each store" and result["version"] == snapshot_data["status"]["version"]
    assert result["sections"] and [t["name"] for t in result["sections"][0]["products"]] == ["Milk 2L", "Tea Bags"]
    assert result["sections"][0]["products"][0]["image"] == "https://img.example/milk.png"
    calls = [c for c in aioclient_mock.mock_calls if str(c[1]).startswith(f"{API}/products")]
    assert calls and all(c[1].query["sort"] == "price" and c[1].query["limit"] == "32" for c in calls)


async def test_the_tracked_view_asks_for_the_full_list_not_the_short_form(hass, hass_ws_client, aioclient_mock, entry, snapshot_data):
    await start(hass, entry, aioclient_mock, snapshot_data)
    aioclient_mock.mock_calls.clear()
    reply = await ask(hass_ws_client, hass, view="tracked")
    assert reply["success"] and reply["result"]["view"] == "tracked"
    tracked = [c for c in aioclient_mock.mock_calls if str(c[1]).startswith(f"{API}/tracked")]
    assert len(tracked) == 1 and "compact" not in tracked[0][1].query
    assert not [c for c in aioclient_mock.mock_calls if str(c[1]).startswith(f"{API}/products")]


async def test_a_second_ask_within_a_minute_does_not_ask_the_app_again(hass, hass_ws_client, aioclient_mock, entry, snapshot_data):
    await start(hass, entry, aioclient_mock, snapshot_data)
    await ask(hass_ws_client, hass, view="stores")
    asked = len(aioclient_mock.mock_calls)
    await ask(hass_ws_client, hass, view="stores")
    assert len(aioclient_mock.mock_calls) == asked


@pytest.mark.parametrize(
    ("status", "code"),
    [(401, "auth_failed"), (403, "api_disabled"), (404, "app_too_old"), (500, "cannot_connect")],
)
async def test_each_way_the_app_can_fail_becomes_its_own_error(hass, hass_ws_client, aioclient_mock, entry, snapshot_data, status, code):
    await start(hass, entry, aioclient_mock, snapshot_data)
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{API}/products", status=status, json={"error": "x"})
    reply = await ask(hass_ws_client, hass, view="stores")
    assert not reply["success"] and reply["error"]["code"] == code and reply["error"]["message"]


async def test_without_the_integration_set_up_it_says_so(hass, hass_ws_client):
    from custom_components.grocery_tracker import dashboard_ws

    dashboard_ws.async_register(hass)
    reply = await ask(hass_ws_client, hass)
    assert not reply["success"] and reply["error"]["code"] == "not_found"


async def test_a_view_or_number_that_is_not_allowed_is_refused(hass, hass_ws_client, aioclient_mock, entry, snapshot_data):
    await start(hass, entry, aioclient_mock, snapshot_data)
    for fields in ({"view": "everything"}, {"per": 0}, {"per": 99}):
        reply = await ask(hass_ws_client, hass, **fields)
        assert not reply["success"] and reply["error"]["code"] == "invalid_format"
