"""Config flow for UniFi Talk."""
from __future__ import annotations

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError

from .api import UniFiTalkApi, UniFiTalkApiError
from .const import (
    CONF_SERVICE_KIND,
    CONF_VERIFY_SSL,
    DOMAIN,
    SERVICE_PHONES,
    SERVICE_USERS,
    SERVICE_CALL_LOGS,
    SUBENTRY_PHONE,
    SUBENTRY_USER,
)


class CannotConnect(HomeAssistantError):
    """Unable to connect to UniFi Talk."""


class InvalidAuth(HomeAssistantError):
    """UniFi OS rejected the credentials."""


class NoTalkAccess(HomeAssistantError):
    """The account authenticated but cannot access UniFi Talk."""


class RateLimited(HomeAssistantError):
    """UniFi OS temporarily rate limited login attempts."""


class SessionRejected(HomeAssistantError):
    """UniFi OS accepted login but rejected the API session."""


async def _validate(hass: HomeAssistant, data: dict) -> None:
    api = UniFiTalkApi(data[CONF_HOST], data[CONF_USERNAME], data[CONF_PASSWORD], data[CONF_VERIFY_SSL])
    try:
        await api.async_login()
        user_info = await api.async_get("/proxy/talk/api/user/info")
        if isinstance(user_info, dict) and user_info.get("user_has_talk_view_permissions") is False:
            raise NoTalkAccess
        await api.async_get("/proxy/talk/api/info")
    except UniFiTalkApiError as err:
        if err.stage == "login" and err.status == 401:
            raise InvalidAuth from err
        if err.stage == "login" and err.status == 429:
            raise RateLimited from err
        if err.stage == "api" and err.status == 403:
            raise NoTalkAccess from err
        if err.stage == "api" and err.status == 401:
            raise SessionRejected from err
        raise CannotConnect from err
    finally:
        await api.async_close()


class UniFiTalkConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @classmethod
    @callback
    def async_get_supported_subentry_types(cls, config_entry):
        """Phones and Users services own their dynamically discovered items."""
        if config_entry.data.get(CONF_SERVICE_KIND) == SERVICE_PHONES:
            return {SUBENTRY_PHONE: ManagedDeviceSubentryFlow}
        if config_entry.data.get(CONF_SERVICE_KIND) == SERVICE_USERS:
            return {SUBENTRY_USER: ManagedDeviceSubentryFlow}
        return {}

    async def async_step_import(self, user_input):
        """Create an internal Phones or Users service entry."""
        kind = user_input.get("service_kind")
        if kind not in (SERVICE_PHONES, SERVICE_USERS, SERVICE_CALL_LOGS) or not user_input.get("parent_entry_id"):
            return self.async_abort(reason="invalid_import")
        title = {
            SERVICE_PHONES: "Phones",
            SERVICE_USERS: "Users",
            SERVICE_CALL_LOGS: "Call logs",
        }[kind]
        return self.async_create_entry(
            title=title,
            data=user_input,
        )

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
            except NoTalkAccess:
                errors["base"] = "no_talk_access"
            except RateLimited:
                errors["base"] = "rate_limited"
            except SessionRejected:
                errors["base"] = "session_rejected"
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


class ManagedDeviceSubentryFlow(config_entries.ConfigSubentryFlow):
    """Subentries are discovered from the Talk API, not entered manually."""

    async def async_step_user(self, user_input=None):
        return self.async_abort(reason="managed_by_integration")
