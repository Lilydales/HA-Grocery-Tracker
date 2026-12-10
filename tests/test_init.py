"""Setting the integration up, what the entities show, and how they follow the app."""
from __future__ import annotations

import copy
from datetime import timedelta

import aiohttp
import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.grocery_tracker.const import CONF_SCAN_INTERVAL, DOMAIN

from .conftest import API, URL, mock_app


async def setup(hass, entry, aioclient_mock, data):
    mock_app(aioclient_mock, data)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def eid(hass, entry, platform, suffix):
    found = er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{entry.entry_id}_{suffix}")
    assert found, f"no {platform} entity for {suffix}"
    return found


def item_id(data, label):
    return next(i["id"] for i in data["tracked"]["tracked"] if i["label"] == label)


async def refresh(hass, seconds=301):
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
    await hass.async_block_till_done(wait_background_tasks=True)       # the poll runs as a background task


async def test_setup_and_unload(hass, aioclient_mock, snapshot_data, entry):
    await setup(hass, entry, aioclient_mock, snapshot_data)
    assert entry.state is ConfigEntryState.LOADED
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_the_main_sensors_show_the_apps_numbers(hass, aioclient_mock, snapshot_data, entry):
    await setup(hass, entry, aioclient_mock, snapshot_data)
    state = hass.states.get(eid(hass, entry, "sensor", "basket_total"))
    assert state.state == "12.97"
    assert state.attributes["unit_of_measurement"] == "AUD" and state.attributes["device_class"] == "monetary"
    assert state.attributes["not_seen"] == ["caviar"]
    assert [s["store"] for s in state.attributes["per_store"]] == ["Coles", "Chemist Warehouse - Mouth Wash"]
    assert hass.states.get(eid(hass, entry, "sensor", "basket_savings")).state == "0.0"
    assert hass.states.get(eid(hass, entry, "sensor", "best_single_store")).state == "Coles"
    assert hass.states.get(eid(hass, entry, "sensor", "tracked_items")).state == "5"
    assert hass.states.get(eid(hass, entry, "sensor", "alerts")).state == "0"
    summary = snapshot_data["tracked"]["summary"]
    for key in ("on_special", "below_target", "not_seen"):
        assert hass.states.get(eid(hass, entry, "sensor", f"tracked_{key}")).state == str(summary[key])


async def test_binary_sensors(hass, aioclient_mock, snapshot_data, entry):
    await setup(hass, entry, aioclient_mock, snapshot_data)
    assert hass.states.get(eid(hass, entry, "binary_sensor", "problem")).state == "off"
    assert hass.states.get(eid(hass, entry, "binary_sensor", "collecting")).state == "off"

    snapshot_data["status"].update(problem=True, collecting_now=["Coles"])
    snapshot_data["alerts"]["counts"] = {"error": 1, "warning": 0, "info": 0}
    snapshot_data["alerts"]["alerts"] = [{"severity": "error", "store": None, "title": "Saving is failing", "detail": "d", "action": "settings"}]
    mock_app(aioclient_mock, snapshot_data)
    await refresh(hass)
    problem = hass.states.get(eid(hass, entry, "binary_sensor", "problem"))
    assert problem.state == "on" and problem.attributes["alerts"][0]["title"] == "Saving is failing"
    collecting = hass.states.get(eid(hass, entry, "binary_sensor", "collecting"))
    assert collecting.state == "on" and collecting.attributes["stores"] == ["Coles"]
    assert hass.states.get(eid(hass, entry, "sensor", "alerts")).state == "1"


async def test_each_tracked_item_gets_a_price_sensor_named_after_it(hass, aioclient_mock, snapshot_data, entry):
    await setup(hass, entry, aioclient_mock, snapshot_data)
    mouthwash = hass.states.get(eid(hass, entry, "sensor", f"tracked_{item_id(snapshot_data, 'mouthwash -60ml')}"))
    assert mouthwash.state == "3.49"
    assert mouthwash.name == "Grocery Tracker mouthwash -60ml"
    assert mouthwash.attributes["below_target"] is True and mouthwash.attributes["cheapest_store"] == "Coles"
    caviar = hass.states.get(eid(hass, entry, "sensor", f"tracked_{item_id(snapshot_data, 'caviar')}"))
    assert caviar.state == "unknown" and caviar.attributes["seen_this_week"] is False


async def test_each_store_gets_its_own_device_with_four_sensors(hass, aioclient_mock, snapshot_data, entry):
    await setup(hass, entry, aioclient_mock, snapshot_data)
    dev_reg = dr.async_get(hass)
    main = dev_reg.async_get_device(identifiers={(DOMAIN, entry.entry_id)})
    assert main.name == "Grocery Tracker" and main.sw_version == "0.17.0" and main.configuration_url == URL
    coles = dev_reg.async_get_device(identifiers={(DOMAIN, f"{entry.entry_id}_store_coles")})
    assert coles.name == "Grocery Tracker - Coles" and coles.via_device_id == main.id
    state = hass.states.get(eid(hass, entry, "sensor", "store_coles_state"))
    assert state.state == "idle" and state.attributes["failure_limit"] == 5
    assert hass.states.get(eid(hass, entry, "sensor", "store_coles_products")).state == "6"
    last = hass.states.get(eid(hass, entry, "sensor", "store_coles_last_collected"))
    assert dt_util.parse_datetime(last.state) == dt_util.parse_datetime("2026-12-09T01:00:00+00:00")
    nxt = hass.states.get(eid(hass, entry, "sensor", "store_coles_next_start"))
    assert dt_util.parse_datetime(nxt.state) == dt_util.parse_datetime("2026-12-12T07:00:00+11:00")
    other_key = snapshot_data["status"]["stores"][1]["key"]
    assert hass.states.get(eid(hass, entry, "sensor", f"store_{other_key}_next_start")).state == "unknown"


async def test_a_new_tracked_item_and_a_new_store_appear_without_a_restart(hass, aioclient_mock, snapshot_data, entry):
    await setup(hass, entry, aioclient_mock, snapshot_data)
    new_item = copy.deepcopy(snapshot_data["tracked"]["tracked"][0]) | {"id": "newitem00001", "label": "green tea"}
    new_store = copy.deepcopy(snapshot_data["status"]["stores"][0]) | {"key": "aldi", "name": "ALDI", "products": 40}
    snapshot_data["tracked"]["tracked"].append(new_item)
    snapshot_data["status"]["stores"].append(new_store)
    mock_app(aioclient_mock, snapshot_data)
    await refresh(hass)
    assert hass.states.get(eid(hass, entry, "sensor", "tracked_newitem00001")).state == "3.49"
    assert hass.states.get(eid(hass, entry, "sensor", "store_aldi_products")).state == "40"


async def test_a_renamed_item_renames_the_sensor_but_keeps_its_entity(hass, aioclient_mock, snapshot_data, entry):
    await setup(hass, entry, aioclient_mock, snapshot_data)
    iid = item_id(snapshot_data, "almond milk")
    entity_id = eid(hass, entry, "sensor", f"tracked_{iid}")
    next(i for i in snapshot_data["tracked"]["tracked"] if i["id"] == iid)["label"] = "oat milk"
    mock_app(aioclient_mock, snapshot_data)
    await refresh(hass)
    assert hass.states.get(entity_id).name == "Grocery Tracker oat milk"


async def test_a_deleted_item_is_removed_only_after_two_refreshes_in_a_row(hass, aioclient_mock, snapshot_data, entry):
    await setup(hass, entry, aioclient_mock, snapshot_data)
    iid = item_id(snapshot_data, "almond milk")
    entity_id = eid(hass, entry, "sensor", f"tracked_{iid}")
    full = copy.deepcopy(snapshot_data)
    snapshot_data["tracked"]["tracked"] = [i for i in snapshot_data["tracked"]["tracked"] if i["id"] != iid]
    mock_app(aioclient_mock, snapshot_data)
    await refresh(hass)
    assert er.async_get(hass).async_get(entity_id) is not None                # once is not enough: the app may have been restarting
    assert hass.states.get(entity_id).state == "unavailable"
    mock_app(aioclient_mock, full)                                           # it came back, so the count starts again
    await refresh(hass, 700)
    assert hass.states.get(entity_id).state != "unavailable"
    mock_app(aioclient_mock, snapshot_data)
    await refresh(hass, 1100)
    await refresh(hass, 1500)
    assert er.async_get(hass).async_get(entity_id) is None
    assert hass.states.get(entity_id) is None


async def test_a_deleted_store_loses_its_entities_and_device(hass, aioclient_mock, snapshot_data, entry):
    await setup(hass, entry, aioclient_mock, snapshot_data)
    other_key = snapshot_data["status"]["stores"][1]["key"]
    dev_reg = dr.async_get(hass)
    ident = {(DOMAIN, f"{entry.entry_id}_store_{other_key}")}
    assert dev_reg.async_get_device(identifiers=ident)
    snapshot_data["status"]["stores"] = snapshot_data["status"]["stores"][:1]
    mock_app(aioclient_mock, snapshot_data)
    await refresh(hass)
    await refresh(hass, 700)
    assert dev_reg.async_get_device(identifiers=ident) is None
    assert er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_store_{other_key}_state") is None
    assert hass.states.get(eid(hass, entry, "sensor", "store_coles_state"))      # the other store is untouched


async def test_a_failed_refresh_never_removes_anything(hass, aioclient_mock, snapshot_data, entry):
    await setup(hass, entry, aioclient_mock, snapshot_data)
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{API}/status", exc=aiohttp.ClientConnectionError())
    for n in range(4):
        await refresh(hass, 301 + 400 * n)
    registry = er.async_get(hass)
    assert len(er.async_entries_for_config_entry(registry, entry.entry_id)) == 8 + 2 + 5 + 8
    assert hass.states.get(eid(hass, entry, "sensor", "basket_total")).state == "unavailable"
    mock_app(aioclient_mock, snapshot_data)
    await refresh(hass, 3000)
    assert hass.states.get(eid(hass, entry, "sensor", "basket_total")).state == "12.97"       # and it recovers by itself


async def test_an_empty_basket_shows_unknown_not_zero(hass, aioclient_mock, snapshot_data, entry):
    snapshot_data["basket"].update(priced_items=0, cheapest_total=0, best_single_store=None, best_single_store_name=None,
                                   best_single_store_total=None, savings_vs_best_single_store=None)
    await setup(hass, entry, aioclient_mock, snapshot_data)
    for suffix in ("basket_total", "basket_savings", "best_single_store"):
        assert hass.states.get(eid(hass, entry, "sensor", suffix)).state == "unknown"


async def test_unreachable_app_means_setup_is_retried(hass, aioclient_mock, entry):
    aioclient_mock.get(f"{API}/status", exc=aiohttp.ClientConnectionError())
    aioclient_mock.get(f"{API}/alerts", exc=aiohttp.ClientConnectionError())
    aioclient_mock.get(f"{API}/basket", exc=aiohttp.ClientConnectionError())
    aioclient_mock.get(f"{API}/tracked", exc=aiohttp.ClientConnectionError())
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_a_refused_token_starts_reauthentication(hass, aioclient_mock, entry):
    for name in ("status", "alerts", "basket", "tracked"):
        aioclient_mock.get(f"{API}/{name}", status=401, json={"error": "unauthorized"})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [f["context"]["source"] for f in flows] == ["reauth"]


async def test_the_api_being_switched_off_is_not_a_bad_token(hass, aioclient_mock, entry):
    for name in ("status", "alerts", "basket", "tracked"):
        aioclient_mock.get(f"{API}/{name}", status=403, json={"error": "api_disabled"})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert hass.config_entries.flow.async_progress_by_handler(DOMAIN) == []


async def test_changing_the_interval_reloads_with_the_new_one(hass, aioclient_mock, snapshot_data, entry):
    await setup(hass, entry, aioclient_mock, snapshot_data)
    assert entry.runtime_data.update_interval == timedelta(minutes=5)
    hass.config_entries.async_update_entry(entry, options={CONF_SCAN_INTERVAL: 30})
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.update_interval == timedelta(minutes=30)


@pytest.mark.parametrize(("saved", "expected"), [(0, 1), (1, 1), (5, 5), (60, 60), (999, 60)])
def test_the_interval_is_always_kept_in_range(saved, expected):
    from custom_components.grocery_tracker.const import scan_interval

    assert scan_interval(saved) == timedelta(minutes=expected)


async def test_diagnostics_hide_the_token_and_address(hass, aioclient_mock, snapshot_data, entry):
    from custom_components.grocery_tracker.diagnostics import async_get_config_entry_diagnostics

    await setup(hass, entry, aioclient_mock, snapshot_data)
    result = await async_get_config_entry_diagnostics(hass, entry)
    assert result["entry"]["data"] == {"url": "**REDACTED**", "token": "**REDACTED**"}
    assert "t" * 40 not in str(result)
    assert result["data"]["basket"]["cheapest_total"] == 12.97 and result["update_interval_seconds"] == 300


async def test_an_app_older_than_0_17_is_reported_clearly_and_retried(hass, aioclient_mock, snapshot_data, entry, caplog):
    for name in ("status", "alerts", "tracked"):
        aioclient_mock.get(f"{API}/{name}", json=snapshot_data[name])
    aioclient_mock.get(f"{API}/basket", status=404, json={"error": "not_found"})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert "older than 0.17.0" in caplog.text
