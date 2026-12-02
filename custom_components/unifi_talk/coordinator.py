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
        for key in (
            "records", "data", "items", "results", "call_logs", "devices", "contacts", "users",
            "user_list", "numbers", "dids", "did_list", "didList", "number_list", "numberList",
        ):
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
    for key in ("display_name", "displayName", "full_name", "fullName", "name", "user_name", "username", "userName"):
        value = user.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    first = user.get("first_name") or user.get("firstName")
    last = user.get("last_name") or user.get("lastName")
    full = " ".join(str(part).strip() for part in (first, last) if part and str(part).strip())
    return full or None


def _index_user(result: dict[str, dict[str, Any]], user: dict[str, Any]) -> None:
    """Index a Talk user using identifiers, extensions, and assigned device MACs."""
    if not _user_display_name(user) and not any(user.get(key) for key in ("first_name", "firstName")):
        return
    safe_user = {
        key: user[key]
        for key in (
            "uuid", "user_uuid", "user_id", "id", "display_name", "displayName",
            "full_name", "fullName", "name", "user_name", "username", "userName",
            "first_name", "firstName", "last_name", "lastName", "ext", "extension",
        )
        if key in user
    }
    # /users uses unique_id or ulp_id, while /devices calls that value user_id.
    for key in ("uuid", "user_uuid", "user_id", "unique_id", "ulp_id", "id"):
        value = user.get(key)
        if value is not None:
            result[str(value)] = safe_user
            result[str(value).lower()] = safe_user
    for key in ("ext", "extension"):
        value = user.get(key)
        if value is not None:
            result[f"ext:{str(value).lower().lstrip('0') or '0'}"] = safe_user
    assigned_devices = user.get("devices") or user.get("device_macs") or user.get("deviceMacs")
    if isinstance(assigned_devices, list):
        for assigned_device in assigned_devices:
            mac = (
                assigned_device.get("mac") or assigned_device.get("device_mac") or assigned_device.get("mac_address")
                if isinstance(assigned_device, dict) else assigned_device
            )
            if isinstance(mac, str) and mac:
                result[f"device:{mac.lower()}"] = safe_user
    elif isinstance(assigned_devices, str) and assigned_devices:
        result[f"device:{assigned_devices.lower()}"] = safe_user


def build_user_map(users: list[dict[str, Any]], number_records: list[dict[str, Any]] | None = None) -> dict[str, dict[str, Any]]:
    """Index safe display fields from user and number-assignment records."""
    result: dict[str, dict[str, Any]] = {}
    for user in users:
        _index_user(result, user)
    for record in number_records or []:
        nested_user = record.get("user_data") or record.get("userData")
        embedded_user = record.get("user") or record.get("assigned_user") or record.get("talk_user") or record.get("talkUser")
        user = nested_user if isinstance(nested_user, dict) else embedded_user
        if isinstance(user, dict):
            _index_user(result, user)

        name = _user_display_name(user) if isinstance(user, dict) else None
        if not name and isinstance(embedded_user, str):
            name = embedded_user.strip() or None
        if not name:
            name = _user_display_name(record)
        if not name:
            continue

        # number/list records commonly contain only a plain `user` name plus
        # `user_id`, `ext`, and `mac`; user_data can supply the UUID aliases.
        user_record = {"full_name": name}
        identifiers = ("uuid", "user_uuid", "user_id", "assigned_user_id", "unique_id", "ulp_id", "id")
        for key in identifiers:
            value = record.get(key)
            if value is None and isinstance(user, dict):
                value = user.get(key)
            if value is not None:
                result[str(value)] = user_record
                result[str(value).lower()] = user_record
        ext = record.get("ext") or record.get("extension") or (user.get("ext") or user.get("extension") if isinstance(user, dict) else None)
        if ext is not None:
            result[f"ext:{str(ext).lower().lstrip('0') or '0'}"] = user_record
        mac = record.get("mac")
        if isinstance(mac, str) and mac:
            result[f"device:{mac.lower()}"] = user_record
        assigned_devices = record.get("devices") or record.get("device") or (user.get("devices") if isinstance(user, dict) else None)
        if isinstance(assigned_devices, dict):
            assigned_devices = [assigned_devices]
        if isinstance(assigned_devices, list):
            for assigned_device in assigned_devices:
                mac = (
                    assigned_device.get("mac") or assigned_device.get("device_mac") or assigned_device.get("mac_address")
                    if isinstance(assigned_device, dict) else assigned_device
                )
                if isinstance(mac, str) and mac:
                    result[f"device:{mac.lower()}"] = user_record
    return result


def build_talk_users(users: list[dict[str, Any]], number_records: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Return display-safe Talk user records, also using number/list as fallback."""
    result: dict[str, dict[str, Any]] = {}
    for record in [*users, *(number_records or [])]:
        nested = record.get("user_data") or record.get("userData")
        user = nested if isinstance(nested, dict) else record
        name = _user_display_name(user)
        if not name and isinstance(record.get("user"), str):
            name = record["user"].strip() or None
        if not name:
            continue
        user_id = (
            _get_user_value(user, "unique_id", "ulp_id", "uuid", "user_uuid", "user_id")
            or record.get("user_id")
        )
        extension = user.get("ext") or user.get("extension") or record.get("ext") or record.get("extension")
        phone_number = (
            user.get("did") or user.get("phone_number")
            or record.get("did") or record.get("phone_number")
        )
        if not phone_number:
            did_list = user.get("did_list") or record.get("did_list") or []
            if isinstance(did_list, str):
                phone_number = did_list.strip() or None
            elif isinstance(did_list, list):
                phone_number = next((str(value).strip() for value in did_list if value and str(value).strip()), None)
        assigned_devices = user.get("devices") or record.get("devices") or record.get("device")
        if isinstance(assigned_devices, dict):
            assigned_devices = [assigned_devices]
        device_macs = []
        if isinstance(assigned_devices, list):
            for assigned_device in assigned_devices:
                mac = (
                    assigned_device.get("mac") or assigned_device.get("device_mac") or assigned_device.get("mac_address")
                    if isinstance(assigned_device, dict) else assigned_device
                )
                if isinstance(mac, str) and mac:
                    device_macs.append(mac.lower())
        if isinstance(record.get("mac"), str) and record["mac"]:
            device_macs.append(record["mac"].lower())
        key = str(user_id or f"{name}|{extension or ''}")
        previous = result.get(key, {})
        result[key] = {
            "name": name,
            "user_id": user_id,
            "extension": extension or previous.get("extension"),
            "phone_number": phone_number or previous.get("phone_number"),
            "device_macs": sorted(set(device_macs) | set(previous.get("device_macs", []))),
        }
    return list(result.values())


def build_phone_line_map(number_records: list[dict[str, Any]]) -> dict[str, str]:
    """Index assigned DIDs by every user, device, and extension reference."""
    result: dict[str, str] = {}
    for record in number_records:
        nodes: list[dict[str, Any]] = []

        def walk(value: Any) -> None:
            if isinstance(value, dict):
                nodes.append(value)
                for child in value.values():
                    walk(child)
            elif isinstance(value, list):
                for child in value:
                    walk(child)

        walk(record)
        dids: list[str] = []
        for node in nodes:
            for key in ("did", "phone_number", "phoneNumber", "phone_number_formatted"):
                value = node.get(key)
                candidates = value if isinstance(value, list) else [value]
                for candidate in candidates:
                    if isinstance(candidate, dict):
                        candidate = _get_user_value(candidate, "did", "phone_number", "phoneNumber", "number")
                    if candidate is not None and str(candidate).strip():
                        dids.append(str(candidate).strip())
            for key in ("did_list", "didList", "phone_number_list"):
                values = node.get(key)
                if isinstance(values, list):
                    for value in values:
                        if isinstance(value, str) and value.strip():
                            dids.append(value.strip())
                        elif isinstance(value, dict):
                            number = _get_user_value(value, "did", "phone_number", "phoneNumber", "number")
                            if number is not None and str(number).strip():
                                dids.append(str(number).strip())
        if not dids:
            continue
        # Prefer the full E.164 DID if several representations are present.
        line = next((did for did in dids if did.startswith("+")), dids[0])

        for node in nodes:
            for key in ("user_id", "assigned_user_id", "uuid", "user_uuid", "unique_id", "ulp_id", "owner_id", "member_id"):
                value = node.get(key)
                if value is not None:
                    result[f"user:{str(value).lower()}"] = line
            for member_id in node.get("member_list", []) or []:
                result[f"user:{str(member_id).lower()}"] = line
            for key in ("ext", "extension"):
                extension = node.get(key)
                if extension is not None:
                    result[f"ext:{str(extension).lower().lstrip('0') or '0'}"] = line
            for extension in node.get("ext_list", []) or []:
                result[f"ext:{str(extension).lower().lstrip('0') or '0'}"] = line
            for key in ("mac", "device_mac", "mac_address"):
                mac = node.get(key)
                if isinstance(mac, str) and mac.strip():
                    result[f"device:{mac.strip().lower()}"] = line
    return result


def resolve_phone_line(device: dict[str, Any], phone_line_map: dict[str, str]) -> str | None:
    """Resolve an assigned DID; never present an extension as a phone line."""
    def line_text(value: Any) -> str | None:
        if isinstance(value, dict):
            for key in ("phone_number", "phoneNumber", "did", "number", "line", "extension", "ext"):
                line = line_text(value.get(key))
                if line:
                    return line
            return None
        if isinstance(value, list):
            for item in value:
                line = line_text(item)
                if line:
                    return line
            return None
        if value is None:
            return None
        text = str(value).strip()
        return text or None

    for key in ("phone_number", "phone_numbers", "did", "line", "line_number", "user_line", "user_line2"):
        value = line_text(device.get(key))
        if value:
            return value
    mac = device.get("mac")
    if mac:
        line = phone_line_map.get(f"device:{str(mac).lower()}")
        if line:
            return line
    for key in ("user_id", "user_uuid", "assigned_user_id", "owner_id", "is_assigned"):
        identifier = device.get(key)
        if identifier:
            line = phone_line_map.get(f"user:{str(identifier).lower()}")
            if line:
                return line
    extension = device.get("ext") or device.get("extension")
    if extension is not None:
        mapped_line = phone_line_map.get(f"ext:{str(extension).lower().lstrip('0') or '0'}")
        if mapped_line:
            return line_text(mapped_line)
    return None


def _get_user_value(user: dict[str, Any], *keys: str) -> Any:
    """Return the first populated user field."""
    return next((user[key] for key in keys if user.get(key) is not None), None)


def resolve_talk_user(device: dict[str, Any], users: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Find the Talk user assigned to a device using stable IDs first."""
    device_ids = {
        str(device[key]).lower()
        for key in ("user_id", "user_uuid", "assigned_user_id", "owner_id", "is_assigned")
        if device.get(key) not in (None, "", False)
    }
    embedded = device.get("user") or device.get("assigned_user")
    if isinstance(embedded, dict):
        device_ids.update(
            str(embedded[key]).lower()
            for key in ("uuid", "user_uuid", "user_id", "unique_id", "ulp_id", "id")
            if embedded.get(key) is not None
        )
    if device_ids:
        for user in users:
            user_id = str(user.get("user_id", "")).lower()
            if user_id and user_id in device_ids:
                return user

    device_mac = str(device.get("mac", "")).lower()
    if device_mac:
        for user in users:
            if device_mac in {str(mac).lower() for mac in user.get("device_macs", [])}:
                return user

    extension = str(device.get("ext") or device.get("extension") or "").lstrip("0")
    if extension:
        matches = [
            user for user in users
            if str(user.get("extension", "")).lstrip("0") == extension
        ]
        if len(matches) == 1:
            return matches[0]
    return None


def resolve_device_user(device: dict[str, Any], user_map: dict[str, dict[str, Any]]) -> str | None:
    """Resolve a device's assigned user name from its embedded data or ID."""
    embedded = device.get("user") or device.get("assigned_user")

    # The stable assignment is the device's Talk user UUID. Prefer it over
    # `device.user`, which can be a local label or a third-party SIP name.
    for key in ("user_id", "user_uuid", "assigned_user_id", "owner_id", "is_assigned"):
        identifier = device.get(key)
        if identifier is not None:
            user = user_map.get(str(identifier)) or user_map.get(str(identifier).lower())
            if user:
                name = _user_display_name(user)
                if name:
                    return name

    if isinstance(embedded, dict):
        name = _user_display_name(embedded)
        if name:
            return name
        for key in ("uuid", "user_uuid", "user_id", "unique_id", "ulp_id", "id"):
            identifier = embedded.get(key)
            user = (user_map.get(str(identifier)) or user_map.get(str(identifier).lower())) if identifier is not None else None
            if user:
                name = _user_display_name(user)
                if name:
                    return name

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
    extension = device.get("ext") or device.get("extension")
    if extension is not None:
        user = user_map.get(f"ext:{str(extension).lower().lstrip('0') or '0'}")
        if user:
            name = _user_display_name(user)
            if name:
                return name
    if isinstance(embedded, str) and embedded.strip():
        # A human-readable device.user is useful only after UUID matching.
        user = user_map.get(embedded.strip()) or user_map.get(embedded.strip().lower())
        if user:
            name = _user_display_name(user)
            if name:
                return name
        if len(embedded.strip()) != 36:
            return embedded.strip()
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

            async def get_users() -> tuple[list[dict[str, Any]], bool]:
                try:
                    return _records(await self.api.async_get("/proxy/talk/api/users")), True
                except UniFiTalkApiError as err:
                    _LOGGER.debug("Could not load Talk users: %s", err)
                    return [], False

            async def get_number_assignments() -> list[dict[str, Any]]:
                try:
                    return _records(await self.api.async_get("/proxy/talk/api/number/list"))
                except UniFiTalkApiError as err:
                    _LOGGER.debug("Could not load Talk number assignments: %s", err)
                    return []

            calls_payload, devices_payload, info, contacts, users_result, number_assignments = await asyncio.gather(
                self.api.async_get("/proxy/talk/api/call_log?page=1"),
                self.api.async_get("/proxy/talk/api/devices"),
                self.api.async_get("/proxy/talk/api/info"),
                get_contacts(),
                get_users(),
                get_number_assignments(),
            )
            users, users_refresh_ok = users_result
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
                "users": build_talk_users(users, number_assignments),
                "users_refresh_ok": users_refresh_ok,
                "user_map": build_user_map(users, number_assignments),
                "phone_line_map": build_phone_line_map([*number_assignments, *users]),
            }
        except UniFiTalkApiError as err:
            raise UpdateFailed(str(err)) from err

    async def async_close(self) -> None:
        await self.api.async_close()
