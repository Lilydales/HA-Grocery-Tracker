"""Sensors: the basket, the tracking summary, one price sensor per tracked item and a few per store."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from . import models
from .const import CURRENCY
from .coordinator import GroceryTrackerConfigEntry, GroceryTrackerCoordinator
from .entity import GroceryTrackerEntity, GroceryTrackerStoreEntity

PARALLEL_UPDATES = 0


def _timestamp(value: Any) -> datetime | None:
    """An ISO time from the app as an aware datetime. A time with no zone is read in Home Assistant's time zone."""
    if not isinstance(value, str) or not value:
        return None
    parsed = dt_util.parse_datetime(value)
    return dt_util.as_utc(parsed) if parsed else None


@dataclass(frozen=True, kw_only=True)
class GroceryTrackerSensorDescription(SensorEntityDescription):
    value_fn: Callable[[dict[str, Any]], Any]
    attrs_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None


@dataclass(frozen=True, kw_only=True)
class StoreSensorDescription(SensorEntityDescription):
    value_fn: Callable[[dict[str, Any]], Any]
    attrs_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None


SENSORS: tuple[GroceryTrackerSensorDescription, ...] = (
    GroceryTrackerSensorDescription(
        key="basket_total",
        translation_key="basket_total",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY,
        suggested_display_precision=2,
        value_fn=models.basket_total,
        attrs_fn=models.basket_attributes,
    ),
    GroceryTrackerSensorDescription(
        key="basket_savings",
        translation_key="basket_savings",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY,
        suggested_display_precision=2,
        value_fn=models.basket_savings,
    ),
    GroceryTrackerSensorDescription(
        key="best_single_store",
        translation_key="best_single_store",
        value_fn=models.best_single_store,
        attrs_fn=models.best_single_store_attributes,
    ),
    GroceryTrackerSensorDescription(
        key="tracked_items",
        translation_key="tracked_items",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=models.tracked_count,
    ),
    GroceryTrackerSensorDescription(
        key="tracked_on_special",
        translation_key="tracked_on_special",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: models.tracked_summary(data, "on_special"),
    ),
    GroceryTrackerSensorDescription(
        key="tracked_below_target",
        translation_key="tracked_below_target",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: models.tracked_summary(data, "below_target"),
    ),
    GroceryTrackerSensorDescription(
        key="tracked_not_seen",
        translation_key="tracked_not_seen",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: models.tracked_summary(data, "not_seen"),
    ),
    GroceryTrackerSensorDescription(
        key="alerts",
        translation_key="alerts",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=models.alert_total,
        attrs_fn=models.alert_attributes,
    ),
)

STORE_SENSORS: tuple[StoreSensorDescription, ...] = (
    StoreSensorDescription(
        key="state",
        translation_key="store_state",
        device_class=SensorDeviceClass.ENUM,
        options=models.STORE_STATES,
        value_fn=models.store_state,
        attrs_fn=models.store_attributes,
    ),
    StoreSensorDescription(
        key="products",
        translation_key="store_products",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda store: store.get("products"),
    ),
    StoreSensorDescription(
        key="last_collected",
        translation_key="store_last_collected",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda store: _timestamp(store.get("last_collected_at")),
    ),
    StoreSensorDescription(
        key="next_start",
        translation_key="store_next_start",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda store: _timestamp(store.get("next_start")),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: GroceryTrackerConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(GroceryTrackerSensor(coordinator, description) for description in SENSORS)

    known_items: set[str] = set()
    known_stores: set[str] = set()

    @callback
    def _add_new() -> None:
        """Tracked items and stores can appear while Home Assistant runs, so check on every refresh."""
        data = coordinator.data
        if not data:
            return
        item_ids = {i["id"] for i in models.tracked_items(data)}
        store_keys = {s["key"] for s in models.stores(data)}
        known_items.intersection_update(item_ids)          # one that went away and came back is added again
        known_stores.intersection_update(store_keys)
        new: list[GroceryTrackerEntity | GroceryTrackerStoreEntity] = []
        for item in models.tracked_items(data):
            if item["id"] not in known_items:
                known_items.add(item["id"])
                new.append(TrackedItemSensor(coordinator, item["id"], str(item.get("label") or item["id"])))
        for store in models.stores(data):
            if store["key"] not in known_stores:
                known_stores.add(store["key"])
                name = str(store.get("name") or store["key"])
                new.extend(StoreSensor(coordinator, store["key"], name, d) for d in STORE_SENSORS)
        if new:
            async_add_entities(new)

    _add_new()
    entry.async_on_unload(coordinator.async_add_listener(_add_new))


class GroceryTrackerSensor(GroceryTrackerEntity, SensorEntity):
    entity_description: GroceryTrackerSensorDescription

    def __init__(self, coordinator: GroceryTrackerCoordinator, description: GroceryTrackerSensorDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        attrs = self.entity_description.attrs_fn
        return attrs(self.coordinator.data) if attrs else None


class TrackedItemSensor(GroceryTrackerEntity, SensorEntity):
    """The lowest price this week for one tracked item. The name follows the item's label in the app."""

    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = CURRENCY
    _attr_suggested_display_precision = 2
    _attr_icon = "mdi:tag-outline"

    def __init__(self, coordinator: GroceryTrackerCoordinator, item_id: str, label: str) -> None:
        super().__init__(coordinator, f"tracked_{item_id}")
        self._item_id = item_id
        self._label = label

    @property
    def name(self) -> str:
        """Follows the label in the app, so renaming an item there renames the sensor's friendly name here."""
        item = self._item
        return str(item.get("label") or self._label) if item else self._label

    @property
    def _item(self) -> dict[str, Any] | None:
        return models.find_item(self.coordinator.data, self._item_id)

    @property
    def available(self) -> bool:
        return super().available and self._item is not None

    @property
    def native_value(self) -> float | None:
        item = self._item
        return models.item_price(item) if item else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        item = self._item
        return models.item_attributes(item) if item else None


class StoreSensor(GroceryTrackerStoreEntity, SensorEntity):
    entity_description: StoreSensorDescription

    def __init__(
        self, coordinator: GroceryTrackerCoordinator, store_key: str, store_name: str, description: StoreSensorDescription
    ) -> None:
        super().__init__(coordinator, store_key, store_name, description.key)
        self.entity_description = description

    @property
    def _store(self) -> dict[str, Any] | None:
        return models.find_store(self.coordinator.data, self.store_key)

    @property
    def available(self) -> bool:
        return super().available and self._store is not None

    @property
    def native_value(self) -> Any:
        store = self._store
        return self.entity_description.value_fn(store) if store else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        store = self._store
        attrs = self.entity_description.attrs_fn
        return attrs(store) if store and attrs else None
