"""The client: addresses, errors and what it sends."""
from __future__ import annotations

import aiohttp
import pytest

from custom_components.grocery_tracker.api import (
    ApiDisabled,
    AppTooOld,
    BadResponse,
    CannotConnect,
    GroceryTrackerClient,
    InvalidAuth,
    normalize_url,
)

from .conftest import API, TOKEN, URL, mock_app


@pytest.mark.parametrize(
    ("typed", "expected"),
    [
        ("http://local-grocery-tracker:8099", "http://local-grocery-tracker:8099"),
        ("http://local-grocery-tracker:8099/", "http://local-grocery-tracker:8099"),
        ("  192.168.1.20:8099 ", "http://192.168.1.20:8099"),
        ("http://192.168.1.20:8099/api/v1", "http://192.168.1.20:8099"),
        ("http://192.168.1.20:8099/api/v1/", "http://192.168.1.20:8099"),
        ("https://groceries.example.com/tracker/api/v1", "https://groceries.example.com/tracker"),
        ("http://host:8099/?x=1#top", "http://host:8099"),
    ],
)
def test_normalize_url_accepts_what_people_type(typed, expected):
    assert normalize_url(typed) == expected


@pytest.mark.parametrize("typed", ["", "   ", "ftp://host", "http://", "http://user:pw@host:8099", "http://[bad"])
def test_normalize_url_refuses_what_is_not_an_address(typed):
    with pytest.raises(ValueError):
        normalize_url(typed)


async def test_requests_carry_the_token_but_ping_does_not(hass, aioclient_mock, snapshot_data):
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    mock_app(aioclient_mock, snapshot_data)
    client = GroceryTrackerClient(async_get_clientsession(hass), URL, TOKEN)
    await client.ping()
    await client.tracked()
    ping_call, tracked_call = aioclient_mock.mock_calls
    assert "Authorization" not in ping_call[3]
    assert tracked_call[3]["Authorization"] == f"Bearer {TOKEN}"
    assert tracked_call[1].query == {"compact": "1"}                       # the short form: three matches per item


async def test_fetch_all_returns_one_snapshot(hass, aioclient_mock, snapshot_data):
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    mock_app(aioclient_mock, snapshot_data)
    data = await GroceryTrackerClient(async_get_clientsession(hass), URL, TOKEN).fetch_all()
    assert set(data) == {"status", "alerts", "basket", "tracked", "version"}
    assert data["version"] == "0.17.0"
    assert data["basket"]["cheapest_total"] == 12.97


@pytest.mark.parametrize(
    ("kwargs", "error"),
    [
        ({"status": 401, "json": {"error": "unauthorized"}}, InvalidAuth),
        ({"status": 403, "json": {"error": "api_disabled"}}, ApiDisabled),
        ({"status": 500, "json": {"error": "internal_error"}}, CannotConnect),
        ({"status": 404, "json": {"error": "not_found"}}, AppTooOld),
        ({"status": 200, "text": "<html>not json</html>"}, BadResponse),
        ({"status": 200, "json": ["a", "list"]}, BadResponse),
        ({"exc": aiohttp.ClientConnectionError("down")}, CannotConnect),
        ({"exc": TimeoutError()}, CannotConnect),
    ],
)
async def test_errors_become_the_right_exception(hass, aioclient_mock, kwargs, error):
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    aioclient_mock.get(f"{API}/status", **kwargs)
    with pytest.raises(error):
        await GroceryTrackerClient(async_get_clientsession(hass), URL, TOKEN).status()


async def test_a_404_on_ping_means_it_is_not_the_app_at_all(hass, aioclient_mock):
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    aioclient_mock.get(f"{API}/ping", status=404, text="Not Found")
    with pytest.raises(BadResponse):
        await GroceryTrackerClient(async_get_clientsession(hass), URL, TOKEN).ping()
