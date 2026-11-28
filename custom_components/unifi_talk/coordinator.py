"""Polling coordinator for UniFi Talk data."""
from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import UniFiTalkApi, UniFiTalkApiError
from .const import DEFAULT_SCAN_INTERVAL

_LOGGER = logging.getLogger(__name__)


def _records(payload: Any) -> list[dict[str, Any]]:
    """Unwrap common UniFi API response shapes."""
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        for key in ("records", "data", "items", "results", "call_logs", "devices", "contacts", "users"):
            value = payload.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
            if isinstance(value, dict):
                nested = _records(value)
                if nested:
                    return nested
    return []


def _phone_keys(value: Any) -> set[str]:
    """Return comparable digit-only forms of a phone number."""
    if value is None:
        return set()
    digits = re.sub(r"\D", "", str(value))
    if not digits:
        return set()
    keys = {digits}
    # This lets a national number match a contact stored with a country code.
    if len(digits) >= 10:
        keys.add(digits[-10:])
    return keys


def _contact_name(contact: dict[str, Any]) -> str | None:
    """Find a contact display name in the common Talk contact shapes."""
    for key in ("display_name", "displayName", "contact_name", "full_name", "fullName", "name"):
        value = contact.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    first = contact.get("first_name") or contact.get("firstName")
    last = contact.get("last_name") or contact.get("lastName")
    full = " ".join(str(part).strip() for part in (first, last) if part and str(part).strip())
    return full or None


def _contact_phone_numbers(contact: dict[str, Any]) -> set[str]:
    """Collect phone values from flat or nested contact records."""
    numbers: set[str] = set()

    def walk(value: Any, phone_context: bool = False) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                normalized_key = key.lower().replace("_", "")
                is_phone_key = any(token in normalized_key for token in ("phone", "mobile", "telephone", "did"))
                is_number_key = normalized_key in {"number", "numbers", "value"}
                if isinstance(child, str) and (is_phone_key or (phone_context and is_number_key)):
                    numbers.update(_phone_keys(child))
                else:
                    walk(child, phone_context or is_phone_key or (phone_context and is_number_key))
        elif isinstance(value, list):
            for child in value:
                if isinstance(child, str) and phone_context:
                    numbers.update(_phone_keys(child))
                else:
                    walk(child, phone_context)

    walk(contact)
    return numbers


def build_contact_map(contacts: list[dict[str, Any]]) -> dict[str, str]:
    """Map normalized contact phone numbers to display names."""
    result: dict[str, str] = {}
    for contact in contacts:
        name = _contact_name(contact)
        if name:
            result.update({number: name for number in _contact_phone_numbers(contact)})
    return result


def _user_display_name(user: dict[str, Any]) -> str | None:
    """Get a safe, human-readable Talk user name."""
    for key in ("display_name", "displayName", "full_name", "fullName", "name"):
        value = user.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    first = user.get("first_name") or user.get("firstName")
    last = user.get("last_name") or user.get("lastName")
    full = " ".join(str(part).strip() for part in (first, last) if part and str(part).strip())
    return full or None


def build_user_map(users: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Index only safe display fields from Talk user records."""
    result: dict[str, dict[str, Any]] = {}
    for user in users:
        safe_user = {
            key: user[key]
            for key in (
                "uuid", "user_uuid", "user_id", "id", "display_name", "displayName",
                "full_name", "fullName", "name", "first_name", "firstName", "last_name", "lastName",
            )
            if key in user
        }
        assigned_devices = user.get("devices")
        safe_devices = [
            {"mac": device["mac"]}
            for device in assigned_devices
            if isinstance(device, dict) and device.get("mac")
        ] if isinstance(assigned_devices, list) else []
        safe_user["devices"] = safe_devices
        for key in ("uuid", "user_uuid", "user_id", "id"):
            value = user.get(key)
            if value is not None:
                result[str(value)] = safe_user
        for assigned_device in safe_devices:
            result[f"device:{str(assigned_device['mac']).lower()}"] = safe_user
    return result


def resolve_device_user(device: dict[str, Any], user_map: dict[str, dict[str, Any]]) -> str | None:
    """Resolve a device's assigned user name from its embedded data or ID."""
    embedded = device.get("user") or device.get("assigned_user")
    if isinstance(embedded, dict):
        name = _user_display_name(embedded)
        if name:
            return name
        for key in ("uuid", "user_uuid", "user_id", "id"):
            identifier = embedded.get(key)
            user = user_map.get(str(identifier)) if identifier is not None else None
            if user:
                name = _user_display_name(user)
                if name:
                    return name
    elif isinstance(embedded, str) and embedded.strip():
        user = user_map.get(embedded.strip())
        if user:
            name = _user_display_name(user)
            if name:
                return name
        # Keep a readable embedded user value only if it is not an opaque UUID.
        if len(embedded.strip()) != 36:
            return embedded.strip()
    for key in ("user_name", "assigned_user_name"):
        value = device.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    mac = device.get("mac")
    if mac:
        user = user_map.get(f"device:{str(mac).lower()}")
        if user:
            name = _user_display_name(user)
            if name:
                return name
    for key in ("user_id", "user_uuid", "assigned_user_id", "owner_id"):
        identifier = device.get(key)
        if identifier is not None:
            user = user_map.get(str(identifier))
            if user:
                name = _user_display_name(user)
                if name:
                    return name
    return None


def resolve_contact_name(contact_map: dict[str, str], number: Any) -> str | None:
    """Resolve a caller number against Talk contacts."""
    for key in _phone_keys(number):
        if key in contact_map:
            return contact_map[key]
    return None


def device_key(device: dict[str, Any]) -> str | None:
    """Stable identity for a physical Talk device."""
    value = device.get("mac") or device.get("uuid") or device.get("id")
    return str(value).lower() if value else None


class UniFiTalkCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    def __init__(self, hass: HomeAssistant, entry) -> None:
        self.hass = hass
        self._last_call_id: str | None = None
        self.api = UniFiTalkApi(
            entry.data["host"], entry.data["username"], entry.data["password"],
            entry.data.get("verify_ssl", False),
        )
        super().__init__(hass, logger=_LOGGER, name="UniFi Talk", update_interval=DEFAULT_SCAN_INTERVAL)

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            async def get_contacts() -> list[dict[str, Any]]:
                try:
                    return _records(await self.api.async_get("/proxy/talk/api/contacts"))
                except UniFiTalkApiError as err:
                    _LOGGER.debug("Could not load Talk contacts: %s", err)
                    return []

            async def get_users() -> list[dict[str, Any]]:
                try:
                    return _records(await self.api.async_get("/proxy/talk/api/users"))
                except UniFiTalkApiError as err:
                    _LOGGER.debug("Could not load Talk users: %s", err)
                    return []

            calls_payload, devices_payload, info, contacts, users = await asyncio.gather(
                self.api.async_get("/proxy/talk/api/call_log?page=1"),
                self.api.async_get("/proxy/talk/api/devices"),
                self.api.async_get("/proxy/talk/api/info"),
                get_contacts(),
                get_users(),
            )
            calls = _records(calls_payload)
            contact_map = build_contact_map(contacts)
            if calls:
                latest = calls[0]
                call_id = latest.get("uuid") or latest.get("id")
                if self._last_call_id is not None and call_id and call_id != self._last_call_id:
                    call_event = dict(latest)
                    caller = latest.get("from") or latest.get("caller") or latest.get("from_number") or latest.get("caller_number")
                    caller_name = resolve_contact_name(contact_map, caller)
                    if caller_name:
                        call_event["caller_name"] = caller_name
                    self.hass.bus.async_fire("unifi_talk_new_call", call_event)
                if call_id:
                    self._last_call_id = call_id
            return {
                "calls": calls,
                "devices": _records(devices_payload),
                "info": info,
                "contacts": contacts,
                "contact_map": contact_map,
                "user_map": build_user_map(users),
            }
        except UniFiTalkApiError as err:
            raise UpdateFailed(str(err)) from err

    async def async_close(self) -> None:
        await self.api.async_close()
