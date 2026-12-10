"""Diagnostics a user can attach to a bug report. The token and the address are removed."""
from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .const import CONF_TOKEN, CONF_URL
from .coordinator import GroceryTrackerConfigEntry

TO_REDACT = {CONF_TOKEN, CONF_URL, "Authorization"}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: GroceryTrackerConfigEntry) -> dict[str, Any]:
    coordinator = entry.runtime_data
    return {
        "entry": {"data": async_redact_data(dict(entry.data), TO_REDACT), "options": dict(entry.options)},
        "last_update_success": coordinator.last_update_success,
        "update_interval_seconds": coordinator.update_interval.total_seconds() if coordinator.update_interval else None,
        "data": coordinator.data,
    }
