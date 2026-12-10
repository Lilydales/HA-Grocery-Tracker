"""Shared fixtures. The snapshot in fixtures/app_snapshot.json is real output from Grocery Tracker 0.17.0."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.grocery_tracker.const import CONF_TOKEN, CONF_URL, DOMAIN

pytest_plugins = "pytest_homeassistant_custom_component"

URL = "http://local-grocery-tracker:8099"
TOKEN = "t" * 40
API = f"{URL}/api/v1"


@pytest.fixture(autouse=True, scope="session")
def mock_bluetooth_adapters():
    """The test plugin patches Bluetooth libraries on every run. This integration never uses Bluetooth, so skip that."""
    yield


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture
def snapshot_data() -> dict:
    """A fresh copy each test, so a test can change it freely."""
    path = Path(__file__).parent / "fixtures" / "app_snapshot.json"
    return copy.deepcopy(json.loads(path.read_text()))


@pytest.fixture
def entry() -> MockConfigEntry:
    return MockConfigEntry(domain=DOMAIN, title="Grocery Tracker", unique_id=URL, data={CONF_URL: URL, CONF_TOKEN: TOKEN})


def mock_app(aioclient_mock, data: dict, *, base: str = API) -> None:
    """Answer every endpoint the integration reads."""
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{base}/ping", json=data["ping"])
    for name in ("status", "alerts", "basket", "tracked"):
        aioclient_mock.get(f"{base}/{name}", json=data[name])
