"""Serves the dashboard card's file and has Home Assistant load it on every dashboard, so the card is in the card picker with nothing to add by hand."""
from __future__ import annotations

from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant

from .const import CARD_URL, CARD_VERSION, LOGGER

CARD_FILE = Path(__file__).parent / "frontend" / "grocery-tracker-card.js"


async def async_register_card(hass: HomeAssistant) -> bool:
    """Serve the file and ask the frontend to load it. Returns False (and says why in the log) when this version of Home Assistant refuses, so that the sensors still work
    and the card can still be added by hand as a dashboard resource at CARD_URL."""
    try:
        await hass.http.async_register_static_paths([StaticPathConfig(CARD_URL, str(CARD_FILE), cache_headers=False)])
        add_extra_js_url(hass, f"{CARD_URL}?v={CARD_VERSION}")
    except Exception as err:  # noqa: BLE001 - the card is an extra: nothing about it may stop the integration loading
        LOGGER.warning("The Grocery Tracker card could not be registered (%s). Add %s as a JavaScript module resource to use it.", err, CARD_URL)
        return False
    return True
