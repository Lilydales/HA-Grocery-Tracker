"""Grocery Tracker: prices, tracked items and the shopping basket from the Grocery Tracker app."""
from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv, device_registry as dr, entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from . import card, dashboard_ws, models
from .api import GroceryTrackerClient
from .const import CONF_TOKEN, CONF_URL, DOMAIN, PRUNE_AFTER_MISSES
from .coordinator import GroceryTrackerConfigEntry, GroceryTrackerCoordinator
from .entity import store_device_id, tracked_unique_prefix

PLATFORMS: list[Platform] = [Platform.SENSOR, Platform.BINARY_SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Once for Home Assistant, not once for each app: the dashboard card and the websocket command it uses."""
    dashboard_ws.async_register(hass)
    await card.async_register_card(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: GroceryTrackerConfigEntry) -> bool:
    client = GroceryTrackerClient(async_get_clientsession(hass), entry.data[CONF_URL], entry.data[CONF_TOKEN])
    coordinator = GroceryTrackerCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()      # not ready, or re-authentication, when this fails
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(coordinator.async_add_listener(_make_pruner(hass, entry, coordinator)))
    entry.async_on_unload(entry.add_update_listener(_reload_on_change))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: GroceryTrackerConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _reload_on_change(hass: HomeAssistant, entry: GroceryTrackerConfigEntry) -> None:
    """Options (the polling interval) or the saved address and token changed."""
    await hass.config_entries.async_reload(entry.entry_id)


def _make_pruner(hass: HomeAssistant, entry: GroceryTrackerConfigEntry, coordinator: GroceryTrackerCoordinator):
    """Remove the entities of a tracked item or store that was deleted in the app.

    It waits until the thing has been missing from PRUNE_AFTER_MISSES successful refreshes in a row, so a restarting
    app that briefly answers with an empty list does not wipe entities and the names or areas someone gave them.
    """
    misses: dict[str, int] = {}

    @callback
    def _prune() -> None:
        data = coordinator.data
        if not coordinator.last_update_success or not data:
            return
        item_prefix = tracked_unique_prefix(entry.entry_id)
        store_prefix = f"{entry.entry_id}_store_"
        item_ids = {i["id"] for i in models.tracked_items(data)}
        store_keys = {s["key"] for s in models.stores(data)}

        ent_reg = er.async_get(hass)
        dev_reg = dr.async_get(hass)
        wanted_stores = {store_device_id(entry.entry_id, k) for k in store_keys}
        stale: set[str] = set()

        for entity in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
            uid = entity.unique_id
            if uid.startswith(item_prefix):
                gone = uid[len(item_prefix):] not in item_ids
            elif uid.startswith(store_prefix):
                gone = not any(uid.startswith(f"{store_prefix}{k}_") for k in store_keys)
            else:
                continue
            if gone:
                stale.add(entity.entity_id)
        for device in dr.async_entries_for_config_entry(dev_reg, entry.entry_id):
            for domain, ident in device.identifiers:
                if domain == DOMAIN and ident.startswith(store_prefix) and ident not in wanted_stores:
                    stale.add(f"device:{device.id}")

        for key in list(misses):
            if key not in stale:
                del misses[key]                       # it came back
        for key in stale:
            misses[key] = misses.get(key, 0) + 1
            if misses[key] < PRUNE_AFTER_MISSES:
                continue
            del misses[key]
            if key.startswith("device:"):
                # Removing a device also removes its entities, so those may already be gone when their turn comes.
                if dev_reg.async_get(key[len("device:"):]):
                    dev_reg.async_update_device(key[len("device:"):], remove_config_entry_id=entry.entry_id)
            elif ent_reg.async_get(key):
                ent_reg.async_remove(key)

    return _prune
