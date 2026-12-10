"""One coordinator reads everything the app offers in a single refresh."""
from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import ApiDisabled, AppTooOld, GroceryTrackerClient, GroceryTrackerError, InvalidAuth
from .const import CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL, DOMAIN, LOGGER, scan_interval

type GroceryTrackerConfigEntry = ConfigEntry[GroceryTrackerCoordinator]


class GroceryTrackerCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Polls the app. A refused token starts re-authentication instead of failing quietly."""

    config_entry: GroceryTrackerConfigEntry

    def __init__(self, hass: HomeAssistant, entry: GroceryTrackerConfigEntry, client: GroceryTrackerClient) -> None:
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=scan_interval(entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)),
        )
        self.client = client

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            return await self.client.fetch_all()
        except InvalidAuth as err:
            raise ConfigEntryAuthFailed("The token was refused. It may have been regenerated in the app's Settings.") from err
        except ApiDisabled as err:
            raise UpdateFailed("The Home Assistant API is switched off in the Grocery Tracker app's Settings.") from err
        except AppTooOld as err:
            raise UpdateFailed("The Grocery Tracker app is older than 0.17.0. Update the app.") from err
        except GroceryTrackerError as err:
            raise UpdateFailed(str(err)) from err
