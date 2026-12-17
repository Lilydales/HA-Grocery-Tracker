"""The one websocket command the dashboard card uses. Home Assistant's frontend is already signed in to Home Assistant, so the card needs no token of its own:
it asks Home Assistant, and this asks the app."""
from __future__ import annotations

import asyncio
import time
from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant

from . import models
from .api import ApiDisabled, AppTooOld, BadResponse, CannotConnect, GroceryTrackerError, InvalidAuth
from .const import DASHBOARD_CACHE_SECONDS, DOMAIN, LOGGER
from .dashboard import (
    DEFAULT_ITEMS,
    DEFAULT_MATCHES,
    DEFAULT_MODE,
    DEFAULT_PER,
    MAX_ITEMS,
    MAX_MATCHES,
    MAX_PER,
    MIN_ITEMS,
    MIN_MATCHES,
    MIN_PER,
    MODES,
    VIEWS,
    fetch_and_build,
)

COMMAND = f"{DOMAIN}/dashboard"
CACHE_KEY = f"{DOMAIN}_dashboard_cache"

# (code, words) for each way the app can fail. The card shows the words.
ERRORS: tuple[tuple[type[GroceryTrackerError], str, str], ...] = (
    (InvalidAuth, "auth_failed", "The app refused the token. Open the Grocery Tracker integration and sign in again."),
    (ApiDisabled, "api_disabled", "The Home Assistant API is switched off in the Grocery Tracker app's Settings."),
    (AppTooOld, "app_too_old", "The Grocery Tracker app is too old for this card. Update the app."),
    (CannotConnect, "cannot_connect", "Home Assistant could not reach the Grocery Tracker app."),
    (BadResponse, "bad_response", "The Grocery Tracker app answered with something unexpected."),
)


def async_register(hass: HomeAssistant) -> None:
    """Register the command once. Called from async_setup, which Home Assistant runs once however many apps are set up."""
    websocket_api.async_register_command(hass, ws_dashboard)


def loaded_entries(hass: HomeAssistant) -> list[Any]:
    return [e for e in hass.config_entries.async_entries(DOMAIN) if e.state is ConfigEntryState.LOADED]


def pick_entry(entries: list[Any], entry_id: str | None) -> Any | None:
    """The app the card means: the one named, or the only one."""
    if entry_id:
        return next((e for e in entries if e.entry_id == entry_id), None)
    return entries[0] if entries else None


def describe(err: GroceryTrackerError) -> tuple[str, str]:
    for kind, code, words in ERRORS:
        if isinstance(err, kind):
            return code, words
    return "unknown", str(err) or "Something went wrong reading the Grocery Tracker app."


@websocket_api.websocket_command(
    {
        vol.Required("type"): COMMAND,
        vol.Optional("view", default="auto"): vol.In(VIEWS),
        vol.Optional("per", default=DEFAULT_PER): vol.All(vol.Coerce(int), vol.Range(min=MIN_PER, max=MAX_PER)),
        vol.Optional("matches", default=DEFAULT_MATCHES): vol.All(vol.Coerce(int), vol.Range(min=MIN_MATCHES, max=MAX_MATCHES)),
        vol.Optional("mode", default=DEFAULT_MODE): vol.In(MODES),
        vol.Optional("items", default=DEFAULT_ITEMS): vol.All(vol.Coerce(int), vol.Range(min=MIN_ITEMS, max=MAX_ITEMS)),
        vol.Optional("history", default=False): bool,
        vol.Optional("entry_id"): str,
    }
)
@websocket_api.async_response
async def ws_dashboard(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    entry = pick_entry(loaded_entries(hass), msg.get("entry_id"))
    if entry is None:
        connection.send_error(msg["id"], "not_found", "Grocery Tracker is not set up in Home Assistant, or is still starting.")
        return
    coordinator = entry.runtime_data
    key = (entry.entry_id, msg["view"], msg["per"], msg["matches"], msg["mode"], msg["items"], msg["history"])
    cache: dict[Any, Any] = hass.data.setdefault(CACHE_KEY, {})
    slot = cache.setdefault(key, {"at": 0.0, "data": None, "lock": asyncio.Lock()})
    try:
        async with slot["lock"]:                                   # two cards asking at once make one request to the app
            if slot["data"] is None or time.monotonic() - slot["at"] > DASHBOARD_CACHE_SECONDS:
                stores = models.stores(coordinator.data or {})
                slot["data"] = await fetch_and_build(
                    coordinator.client, stores, msg["view"], msg["per"], matches=msg["matches"], mode=msg["mode"], items=msg["items"], history=msg["history"]
                )
                slot["data"]["version"] = (coordinator.data or {}).get("version")
                slot["at"] = time.monotonic()
            result = slot["data"]
    except GroceryTrackerError as err:
        code, words = describe(err)
        LOGGER.debug("The dashboard card could not read the app: %s", err)
        connection.send_error(msg["id"], code, words)
        return
    connection.send_result(msg["id"], result)
