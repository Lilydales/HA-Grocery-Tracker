"""Shared base for every Grocery Tracker entity."""
from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import GroceryTrackerCoordinator


def main_device_id(entry_id: str) -> str:
    return entry_id


def store_device_id(entry_id: str, store_key: str) -> str:
    return f"{entry_id}_store_{store_key}"


def tracked_unique_prefix(entry_id: str) -> str:
    return f"{entry_id}_tracked_"


class GroceryTrackerEntity(CoordinatorEntity[GroceryTrackerCoordinator]):
    """An entity on the main Grocery Tracker device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: GroceryTrackerCoordinator, unique_suffix: str) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_{unique_suffix}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, main_device_id(entry.entry_id))},
            name="Grocery Tracker",
            manufacturer="Grocery Tracker",
            model="Grocery Tracker app",
            sw_version=(coordinator.data or {}).get("version"),
            configuration_url=coordinator.client.base_url,
        )


class GroceryTrackerStoreEntity(CoordinatorEntity[GroceryTrackerCoordinator]):
    """An entity on a store's own device, which sits under the main device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: GroceryTrackerCoordinator, store_key: str, store_name: str, unique_suffix: str) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self.store_key = store_key
        self._attr_unique_id = f"{entry.entry_id}_store_{store_key}_{unique_suffix}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, store_device_id(entry.entry_id, store_key))},
            name=f"Grocery Tracker - {store_name}",
            manufacturer="Grocery Tracker",
            model="Store",
            via_device=(DOMAIN, main_device_id(entry.entry_id)),
        )
