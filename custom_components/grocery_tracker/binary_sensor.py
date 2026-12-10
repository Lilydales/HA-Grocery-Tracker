"""Binary sensors: is anything wrong, and is the app collecting prices right now."""
from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import models
from .coordinator import GroceryTrackerConfigEntry, GroceryTrackerCoordinator
from .entity import GroceryTrackerEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: GroceryTrackerConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    async_add_entities([ProblemBinarySensor(coordinator), CollectingBinarySensor(coordinator)])


class ProblemBinarySensor(GroceryTrackerEntity, BinarySensorEntity):
    """On when the app reports an error. Warnings alone do not turn it on."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_translation_key = "problem"

    def __init__(self, coordinator: GroceryTrackerCoordinator) -> None:
        super().__init__(coordinator, "problem")

    @property
    def is_on(self) -> bool:
        return models.problem(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return models.alert_attributes(self.coordinator.data)


class CollectingBinarySensor(GroceryTrackerEntity, BinarySensorEntity):
    """On while any store is collecting, waiting between pages or retrying."""

    _attr_device_class = BinarySensorDeviceClass.RUNNING
    _attr_translation_key = "collecting"

    def __init__(self, coordinator: GroceryTrackerCoordinator) -> None:
        super().__init__(coordinator, "collecting")

    @property
    def is_on(self) -> bool:
        return bool(models.collecting_now(self.coordinator.data))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"stores": models.collecting_now(self.coordinator.data)}
