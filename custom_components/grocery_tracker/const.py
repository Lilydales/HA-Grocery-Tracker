"""Constants for the Grocery Tracker integration."""
from __future__ import annotations

from datetime import timedelta
import logging

DOMAIN = "grocery_tracker"
LOGGER = logging.getLogger(__package__)

CONF_URL = "url"
CONF_TOKEN = "token"
CONF_SCAN_INTERVAL = "scan_interval"  # minutes

# The Grocery Tracker app runs as a local Home Assistant app (add-on). Its hostname is the slug with dashes.
DEFAULT_URL = "http://local-grocery-tracker:8099"
DEFAULT_SCAN_INTERVAL = 5
MIN_SCAN_INTERVAL = 1
MAX_SCAN_INTERVAL = 60

REQUEST_TIMEOUT = 30  # seconds
CURRENCY = "AUD"

# Stop listing after this many entries in an attribute, so the recorder never has to store a huge state.
MAX_ATTRIBUTE_ITEMS = 25

# A tracked item or store must be missing from this many successful updates in a row before its entities are removed.
# This avoids deleting them (and any renames) because the app was briefly empty while it restarted.
PRUNE_AFTER_MISSES = 2

# The dashboard card asks for what it shows through one websocket command (see dashboard_ws.py). The answer is kept this long, so several cards, or a card and its
# editor, share one fetch from the app instead of making one each.
DASHBOARD_CACHE_SECONDS = 60

# The card is one file in this integration's frontend folder, served at CARD_URL and loaded by Home Assistant for every dashboard (see card.py). CARD_VERSION is added to
# its address so a browser fetches the new file after an update. Keep it equal to the version in manifest.json (a test checks it).
CARD_URL = f"/{DOMAIN}_static/grocery-tracker-card.js"
CARD_VERSION = "0.3.1"


def scan_interval(minutes: int | float) -> timedelta:
    """The polling interval for a number of minutes, kept within the allowed range."""
    return timedelta(minutes=min(MAX_SCAN_INTERVAL, max(MIN_SCAN_INTERVAL, int(minutes))))
