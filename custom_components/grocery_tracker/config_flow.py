"""Set-up, re-authentication, reconfiguration and options."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import ApiDisabled, AppTooOld, BadResponse, CannotConnect, GroceryTrackerClient, InvalidAuth, normalize_url
from .const import (
    CONF_SCAN_INTERVAL,
    CONF_TOKEN,
    CONF_URL,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_URL,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)

TOKEN_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD, autocomplete="off"))
URL_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.URL))


def _schema(url: str = DEFAULT_URL, *, ask_url: bool = True) -> vol.Schema:
    fields: dict[Any, Any] = {}
    if ask_url:
        fields[vol.Required(CONF_URL, default=url)] = URL_SELECTOR
    fields[vol.Required(CONF_TOKEN)] = TOKEN_SELECTOR
    return vol.Schema(fields)


async def _check(hass: HomeAssistant, raw_url: str, token: str) -> tuple[str, dict[str, str]]:
    """(the clean address, errors). Empty errors mean the app answered and accepted the token."""
    try:
        url = normalize_url(raw_url)
    except ValueError:
        return raw_url, {CONF_URL: "invalid_url"}
    client = GroceryTrackerClient(async_get_clientsession(hass), url, token.strip())
    try:
        await client.ping()                  # reachable, and the API is on. Needs no token.
        await client.status()                # needs the token, so a wrong one is caught here
        await client.basket()                # added in app 0.17.0, so an older app is caught here
    except InvalidAuth:
        return url, {CONF_TOKEN: "invalid_auth"}
    except ApiDisabled:
        return url, {"base": "api_disabled"}
    except AppTooOld:
        return url, {"base": "app_too_old"}
    except CannotConnect:
        return url, {"base": "cannot_connect"}
    except BadResponse:
        return url, {"base": "not_grocery_tracker"}
    return url, {}


class GroceryTrackerConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        url = DEFAULT_URL
        if user_input is not None:
            url, errors = await _check(self.hass, user_input[CONF_URL], user_input[CONF_TOKEN])
            if not errors:
                await self.async_set_unique_id(url.lower())
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title="Grocery Tracker",
                    data={CONF_URL: url, CONF_TOKEN: user_input[CONF_TOKEN].strip()},
                )
            url = user_input[CONF_URL]
        return self.async_show_form(step_id="user", data_schema=_schema(url), errors=errors)

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """The token was refused, usually because it was regenerated in the app's Settings."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            _, errors = await _check(self.hass, entry.data[CONF_URL], user_input[CONF_TOKEN])
            if not errors:
                return self.async_update_reload_and_abort(entry, data_updates={CONF_TOKEN: user_input[CONF_TOKEN].strip()})
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=_schema(ask_url=False),
            errors=errors,
            description_placeholders={"url": entry.data[CONF_URL]},
        )

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Change the address or the token without removing the integration, which would lose entity names and areas."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        url = entry.data[CONF_URL]
        if user_input is not None:
            url, errors = await _check(self.hass, user_input[CONF_URL], user_input[CONF_TOKEN])
            other = self.hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, url.lower())
            if not errors and other is not None and other.entry_id != entry.entry_id:
                errors = {CONF_URL: "already_configured"}
            if not errors:
                return self.async_update_reload_and_abort(
                    entry,
                    unique_id=url.lower(),
                    data_updates={CONF_URL: url, CONF_TOKEN: user_input[CONF_TOKEN].strip()},
                )
            url = user_input[CONF_URL]
        return self.async_show_form(step_id="reconfigure", data_schema=_schema(url), errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry) -> GroceryTrackerOptionsFlow:
        return GroceryTrackerOptionsFlow()


class GroceryTrackerOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data={CONF_SCAN_INTERVAL: int(user_input[CONF_SCAN_INTERVAL])})
        current = self.config_entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        schema = vol.Schema(
            {
                vol.Required(CONF_SCAN_INTERVAL, default=current): NumberSelector(
                    NumberSelectorConfig(
                        min=MIN_SCAN_INTERVAL,
                        max=MAX_SCAN_INTERVAL,
                        step=1,
                        unit_of_measurement="min",
                        mode=NumberSelectorMode.BOX,
                    )
                )
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
