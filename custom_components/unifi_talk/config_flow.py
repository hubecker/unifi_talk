"""Config flow for UniFi Talk."""
from __future__ import annotations

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from .api import UniFiTalkApi, UniFiTalkApiError
from .const import CONF_VERIFY_SSL, DOMAIN


class CannotConnect(HomeAssistantError):
    """Unable to connect to UniFi Talk."""


class InvalidAuth(HomeAssistantError):
    """Invalid credentials or non-local account."""


async def _validate(hass: HomeAssistant, data: dict) -> None:
    api = UniFiTalkApi(data[CONF_HOST], data[CONF_USERNAME], data[CONF_PASSWORD], data[CONF_VERIFY_SSL])
    try:
        await api.async_get("/proxy/talk/api/info")
    except UniFiTalkApiError as err:
        message = str(err)
        if "401" in message or "403" in message or "Login failed" in message:
            raise InvalidAuth from err
        raise CannotConnect from err
    finally:
        await api.async_close()


class UniFiTalkConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip().removeprefix("https://").removeprefix("http://").rstrip("/")
            user_input[CONF_HOST] = host
            await self.async_set_unique_id(host.lower())
            self._abort_if_unique_id_configured()
            try:
                await _validate(self.hass, user_input)
            except InvalidAuth:
                errors["base"] = "invalid_auth"
            except CannotConnect:
                errors["base"] = "cannot_connect"
            else:
                return self.async_create_entry(title=f"UniFi Talk ({host})", data=user_input)
        schema = vol.Schema({
            vol.Required(CONF_HOST): str,
            vol.Required(CONF_USERNAME): str,
            vol.Required(CONF_PASSWORD): str,
            vol.Optional(CONF_VERIFY_SSL, default=False): bool,
        })
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)
