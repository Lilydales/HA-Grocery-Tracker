"""Set-up, re-authentication, reconfiguration and options."""
from __future__ import annotations

from unittest.mock import patch

import aiohttp
import pytest
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType

from custom_components.grocery_tracker.const import CONF_SCAN_INTERVAL, CONF_TOKEN, CONF_URL, DOMAIN

from .conftest import API, TOKEN, URL, mock_app

NEW_TOKEN = "n" * 40


@pytest.fixture(autouse=True)
def no_real_setup():
    """These tests are about the flow. Setting the entry up is tested in test_init."""
    with patch("custom_components.grocery_tracker.async_setup_entry", return_value=True):
        yield


async def start(hass):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "user"
    return result


async def test_the_form_defaults_to_the_local_app_address(hass):
    result = await start(hass)
    default = next(k for k in result["data_schema"].schema if k == CONF_URL).default()
    assert default == "http://local-grocery-tracker:8099"


async def test_user_flow_creates_an_entry_with_the_clean_address(hass, aioclient_mock, snapshot_data):
    mock_app(aioclient_mock, snapshot_data)
    result = await start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: f" {URL}/api/v1/ ", CONF_TOKEN: f"  {TOKEN} "}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Grocery Tracker"
    assert result["data"] == {CONF_URL: URL, CONF_TOKEN: TOKEN}              # no /api/v1, no stray spaces
    assert result["result"].unique_id == URL


@pytest.mark.parametrize(
    ("register", "field", "error"),
    [
        (lambda m, d: m.get(f"{API}/ping", exc=aiohttp.ClientConnectionError()), "base", "cannot_connect"),
        (lambda m, d: m.get(f"{API}/ping", status=403, json={"error": "api_disabled"}), "base", "api_disabled"),
        (lambda m, d: m.get(f"{API}/ping", text="<html>router login</html>"), "base", "not_grocery_tracker"),
        (lambda m, d: m.get(f"{API}/ping", status=404, text="Not Found"), "base", "not_grocery_tracker"),
        (lambda m, d: (m.get(f"{API}/ping", json=d["ping"]), m.get(f"{API}/status", json=d["status"]),
                       m.get(f"{API}/basket", status=404, json={"error": "not_found"})), "base", "app_too_old"),
        (lambda m, d: (m.get(f"{API}/ping", json=d["ping"]), m.get(f"{API}/status", status=401, json={"error": "unauthorized"})),
         CONF_TOKEN, "invalid_auth"),
    ],
)
async def test_user_flow_errors_and_recovery(hass, aioclient_mock, snapshot_data, register, field, error):
    register(aioclient_mock, snapshot_data)
    result = await start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_URL: URL, CONF_TOKEN: TOKEN})
    assert result["type"] is FlowResultType.FORM and result["errors"] == {field: error}
    mock_app(aioclient_mock, snapshot_data)                                   # the problem is fixed, the same form works again
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_URL: URL, CONF_TOKEN: TOKEN})
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_a_bad_address_is_refused_without_calling_the_network(hass, aioclient_mock):
    result = await start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_URL: "ftp://nope", CONF_TOKEN: TOKEN})
    assert result["errors"] == {CONF_URL: "invalid_url"}
    assert aioclient_mock.call_count == 0


async def test_the_same_app_cannot_be_added_twice(hass, aioclient_mock, snapshot_data, entry):
    entry.add_to_hass(hass)
    mock_app(aioclient_mock, snapshot_data)
    result = await start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_URL: URL.upper().replace("HTTP", "http"), CONF_TOKEN: TOKEN})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "already_configured"


async def test_reauth_replaces_only_the_token(hass, aioclient_mock, snapshot_data, entry):
    entry.add_to_hass(hass)
    mock_app(aioclient_mock, snapshot_data)
    result = await entry.start_reauth_flow(hass)
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "reauth_confirm"
    assert set(result["data_schema"].schema) == {CONF_TOKEN}
    assert result["description_placeholders"]["url"] == URL
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_TOKEN: NEW_TOKEN})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "reauth_successful"
    assert entry.data == {CONF_URL: URL, CONF_TOKEN: NEW_TOKEN}


async def test_reauth_with_another_wrong_token_stays_on_the_form(hass, aioclient_mock, snapshot_data, entry):
    entry.add_to_hass(hass)
    aioclient_mock.get(f"{API}/ping", json=snapshot_data["ping"])
    aioclient_mock.get(f"{API}/status", status=401, json={"error": "unauthorized"})
    result = await entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_TOKEN: "still-wrong"})
    assert result["type"] is FlowResultType.FORM and result["errors"] == {CONF_TOKEN: "invalid_auth"}
    assert entry.data[CONF_TOKEN] == TOKEN


async def test_reconfigure_changes_the_address_and_keeps_the_entry(hass, aioclient_mock, snapshot_data, entry):
    entry.add_to_hass(hass)
    new_url = "http://192.168.1.20:8099"
    mock_app(aioclient_mock, snapshot_data, base=f"{new_url}/api/v1")
    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "reconfigure"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_URL: new_url, CONF_TOKEN: NEW_TOKEN})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "reconfigure_successful"
    assert entry.data == {CONF_URL: new_url, CONF_TOKEN: NEW_TOKEN}
    assert entry.unique_id == new_url
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1


async def test_reconfigure_with_the_same_address_is_allowed(hass, aioclient_mock, snapshot_data, entry):
    entry.add_to_hass(hass)
    mock_app(aioclient_mock, snapshot_data)
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_URL: URL, CONF_TOKEN: NEW_TOKEN})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_TOKEN] == NEW_TOKEN


async def test_reconfigure_cannot_take_an_address_that_is_another_entry(hass, aioclient_mock, snapshot_data, entry):
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry.add_to_hass(hass)
    other = "http://192.168.1.20:8099"
    MockConfigEntry(domain=DOMAIN, unique_id=other, data={CONF_URL: other, CONF_TOKEN: TOKEN}).add_to_hass(hass)
    mock_app(aioclient_mock, snapshot_data, base=f"{other}/api/v1")
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_URL: other, CONF_TOKEN: TOKEN})
    assert result["type"] is FlowResultType.FORM and result["errors"] == {CONF_URL: "already_configured"}
    assert entry.data[CONF_URL] == URL


async def test_options_set_the_polling_interval(hass, entry):
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "init"
    result = await hass.config_entries.options.async_configure(result["flow_id"], {CONF_SCAN_INTERVAL: 15})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {CONF_SCAN_INTERVAL: 15}


async def test_options_refuse_an_interval_outside_one_to_sixty(hass, entry):
    import voluptuous as vol

    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    for bad in (0, 61, -5):
        with pytest.raises(vol.Invalid):
            await hass.config_entries.options.async_configure(result["flow_id"], {CONF_SCAN_INTERVAL: bad})
