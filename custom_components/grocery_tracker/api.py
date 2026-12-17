"""A small client for the Grocery Tracker app's read-only JSON API. It knows nothing about Home Assistant entities."""
from __future__ import annotations

import asyncio
from typing import Any
from urllib.parse import quote

import aiohttp
from yarl import URL

from .const import REQUEST_TIMEOUT

API_PREFIX = "/api/v1"


class GroceryTrackerError(Exception):
    """Base class for everything the client raises."""


class CannotConnect(GroceryTrackerError):
    """The app did not answer, or answered with an error."""


class InvalidAuth(GroceryTrackerError):
    """The token was refused."""


class ApiDisabled(GroceryTrackerError):
    """The app is reachable but its Home Assistant API is switched off in the app's Settings."""


class AppTooOld(GroceryTrackerError):
    """The app answers, but has no basket endpoint, so it is older than 0.17.0."""


class BadResponse(GroceryTrackerError):
    """The app answered with something that is not the JSON this integration expects."""


def normalize_url(raw: str) -> str:
    """Turn what the user typed into the app's base address, such as http://local-grocery-tracker:8099.

    A missing scheme becomes http, a trailing slash or an /api/v1 suffix is dropped, and anything that is not
    an http(s) address with a host raises ValueError.
    """
    text = (raw or "").strip()
    if not text:
        raise ValueError("empty")
    if "://" not in text:
        text = f"http://{text}"
    try:
        url = URL(text)
    except ValueError as err:
        raise ValueError("invalid") from err
    if url.scheme not in ("http", "https") or not url.host or url.user or url.password:
        raise ValueError("invalid")
    path = url.path.rstrip("/")
    if path.endswith(API_PREFIX):
        path = path[: -len(API_PREFIX)]
    base = url.with_path(path or "/").with_query(None).with_fragment(None)
    return str(base).rstrip("/")


class GroceryTrackerClient:
    """Reads the app's API. Every call returns the decoded JSON object."""

    def __init__(self, session: aiohttp.ClientSession, base_url: str, token: str) -> None:
        self._session = session
        self._base = base_url.rstrip("/")
        self._token = token

    @property
    def base_url(self) -> str:
        return self._base

    async def _get(self, path: str, params: dict[str, str] | None = None, *, auth: bool = True) -> dict[str, Any]:
        headers = {"Accept": "application/json"}
        if auth:
            headers["Authorization"] = f"Bearer {self._token}"
        try:
            async with self._session.get(
                f"{self._base}{API_PREFIX}{path}",
                headers=headers,
                params=params,
                timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT),
            ) as response:
                if response.status == 401:
                    raise InvalidAuth("The token was refused")
                if response.status == 403:
                    raise ApiDisabled("The API is switched off in the app's Settings")
                if response.status == 404:
                    if path == "/ping":
                        raise BadResponse("Nothing at this address looks like Grocery Tracker")
                    raise AppTooOld("This app has no /api/v1" + path + ", so it is older than 0.17.0")
                if response.status >= 400:
                    raise CannotConnect(f"The app answered HTTP {response.status}")
                data = await response.json(content_type=None)
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise CannotConnect(f"Could not reach the app: {err or type(err).__name__}") from err
        except ValueError as err:
            raise BadResponse("The app did not return JSON") from err
        if not isinstance(data, dict):
            raise BadResponse("The app returned an unexpected answer")
        return data

    async def ping(self) -> dict[str, Any]:
        """Needs no token. Confirms the app is reachable and the API is on."""
        return await self._get("/ping", auth=False)

    async def status(self) -> dict[str, Any]:
        return await self._get("/status")

    async def alerts(self) -> dict[str, Any]:
        return await self._get("/alerts")

    async def basket(self) -> dict[str, Any]:
        return await self._get("/basket")

    async def tracked(self) -> dict[str, Any]:
        return await self._get("/tracked", {"compact": "1"})

    async def tracked_full(self) -> dict[str, Any]:
        """The tracking list with every match's photo and link, which the dashboard card draws. The sensors use the short form above."""
        return await self._get("/tracked")

    async def history(self, item_id: str) -> dict[str, Any]:
        """The lowest matching price of one tracked item in each saved week, newest first: the little price history on the dashboard card."""
        return await self._get(f"/tracked/{quote(str(item_id), safe='')}/history")

    async def products(self, store: str, limit: int) -> list[dict[str, Any]]:
        """The cheapest `limit` products of one store this week, cheapest first, with their photos and links."""
        data = await self._get("/products", {"store": store, "sort": "price", "limit": str(int(limit))})
        rows = data.get("products")
        if not isinstance(rows, list):
            raise BadResponse("The app's product list was not a list")
        return [row for row in rows if isinstance(row, dict)]

    async def fetch_all(self) -> dict[str, Any]:
        """Everything the integration shows, fetched together so one refresh is one consistent snapshot."""
        status, alerts, basket, tracked = await asyncio.gather(
            self.status(), self.alerts(), self.basket(), self.tracked()
        )
        return {
            "status": status,
            "alerts": alerts,
            "basket": basket,
            "tracked": tracked,
            "version": status.get("version"),
        }
