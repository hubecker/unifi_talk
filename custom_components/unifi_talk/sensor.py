"""Sensors for UniFi Talk."""
from __future__ import annotations

import logging
from types import MappingProxyType

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.device_registry import DeviceEntryType
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import slugify

from .const import (
    CONF_PARENT_ENTRY_ID,
    CONF_SERVICE_KIND,
    DOMAIN,
    MISSING_RECORD_CONFIRMATIONS,
    SERVICE_PHONES,
    SERVICE_USERS,
    SERVICE_CALL_LOGS,
    SUBENTRY_PHONE,
    SUBENTRY_USER,
)
from .coordinator import (
    UniFiTalkCoordinator,
    device_key,
    resolve_contact_name,
    resolve_device_user,
    resolve_phone_line,
    resolve_talk_user,
)

_LOGGER = logging.getLogger(__name__)


def _get(record: dict, *keys: str):
    for key in keys:
        if record.get(key) is not None:
            return record[key]
    return None


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities) -> None:
    service_kind = entry.data.get(CONF_SERVICE_KIND)
    if service_kind:
        parent_entry = hass.config_entries.async_get_entry(entry.data[CONF_PARENT_ENTRY_ID])
        coordinator: UniFiTalkCoordinator = hass.data[DOMAIN][parent_entry.entry_id]
        if service_kind == SERVICE_CALL_LOGS:
            registry = dr.async_get(hass)
            registry.async_get_or_create(
                config_entry_id=entry.entry_id,
                identifiers={(DOMAIN, f"{parent_entry.entry_id}_call_logs")},
                name="Call logs",
                manufacturer="Ubiquiti",
                model="UniFi Talk Call logs",
                entry_type=DeviceEntryType.SERVICE,
            )
            async_add_entities([TalkCallLogsSensor(coordinator, parent_entry, entry)])
            return
        await _async_setup_group(hass, entry, parent_entry, coordinator, async_add_entities)
        return

    coordinator: UniFiTalkCoordinator = hass.data[DOMAIN][entry.entry_id]
    device_registry = dr.async_get(hass)
    system = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, entry.entry_id)},
        name="UniFi Talk system",
        manufacturer="Ubiquiti",
        model="System",
        entry_type=DeviceEntryType.SERVICE,
    )

    # Entity IDs created before the Phones/Users layout included the host in
    # the device name. Preserve unique IDs but move those entities to stable,
    # host-independent object IDs when they are still available.
    registry = er.async_get(hass)
    desired_ids: dict[str, str] = {}
    for user in coordinator.data.get("users", []):
        user_id = user.get("user_id")
        if user_id:
            user_name = user.get("name") or user.get("extension") or str(user_id)
            desired_ids[f"{entry.entry_id}_talk_user_{str(user_id).lower()}"] = (
                f"unifi_talk_benutzer_{slugify(str(user_name))}"
            )
    for device in coordinator.data.get("devices", []):
        key = device_key(device)
        if not key:
            continue
        phone_name = _get(device, "name", "display_name", "mac") or key
        desired_ids[f"{entry.entry_id}_phone_{key}"] = (
            f"unifi_talk_{slugify(str(phone_name))}_status"
        )
        for field in ("person", "phone_line", "extension"):
            field_slug = {"person": "person", "phone_line": "phone_line", "extension": "extension"}[field]
            desired_ids[f"{entry.entry_id}_phone_{key}_{field}"] = (
                f"unifi_talk_{slugify(str(phone_name))}_{field_slug}"
            )
    for unique_id, object_id in desired_ids.items():
        current_id = registry.async_get_entity_id("sensor", DOMAIN, unique_id)
        target_id = f"sensor.{object_id}"
        target_entry = registry.async_get(target_id)
        if current_id and current_id != target_id and target_entry is None:
            registry.async_update_entity(current_id, new_entity_id=target_id)

    async_add_entities([
        TalkCallSensor(coordinator, entry),
        TalkSystemSensor(coordinator, entry),
        TalkDevicesSensor(coordinator, entry),
        TalkUsersSensor(coordinator, entry),
    ])


def _group_subentry_id(kind: str, key: str) -> str:
    """Stable config-subentry identifier for one phone or Talk user."""
    return slugify(f"{kind}_{key}")


async def _async_setup_group(
    hass: HomeAssistant,
    group_entry: ConfigEntry,
    parent_entry: ConfigEntry,
    coordinator: UniFiTalkCoordinator,
    async_add_entities,
) -> None:
    """Register one device entity under its Phones or Users service entry."""
    is_phone_group = group_entry.data[CONF_SERVICE_KIND] == SERVICE_PHONES
    registry = dr.async_get(hass)
    known = {subentry.subentry_id for subentry in group_entry.subentries.values()}
    active: set[str] = set()
    missing_polls: dict[str, int] = {}

    def add_records() -> None:
        records = coordinator.data.get("devices", []) if is_phone_group else coordinator.data.get("users", [])
        present_subentry_ids: set[str] = set()
        subentry_type = SUBENTRY_PHONE if is_phone_group else SUBENTRY_USER
        users_refresh_ok = coordinator.data.get("users_refresh_ok", True)
        if is_phone_group or users_refresh_ok:
            present_subentry_ids = {
                _group_subentry_id(subentry_type, key)
                for record in records
                if (
                    key := (
                        device_key(record)
                        if is_phone_group
                        else str(record.get("user_id") or "").lower()
                    )
                )
            }
        entities_by_subentry: dict[str, list[SensorEntity]] = {}
        for record in records:
            key = device_key(record) if is_phone_group else str(record.get("user_id") or "").lower()
            if not key:
                continue
            kind = SUBENTRY_PHONE if is_phone_group else SUBENTRY_USER
            subentry_id = _group_subentry_id(kind, key)
            if subentry_id in active:
                continue
            label = (
                _get(record, "display_name", "name", "mac") or key
                if is_phone_group
                else record.get("name") or record.get("extension") or key
            )
            if subentry_id not in known:
                subentry = ConfigSubentry(
                    data=MappingProxyType({"key": key}),
                    subentry_id=subentry_id,
                    subentry_type=kind,
                    title=str(label),
                    unique_id=key,
                )
                hass.config_entries.async_add_subentry(group_entry, subentry)
                known.add(subentry_id)
            active.add(subentry_id)
            old_identifier = (
                f"{parent_entry.data['host']}_{key}"
                if is_phone_group
                else f"{parent_entry.data['host']}_talk_user_{key}"
            )
            old_device = registry.async_get_device_by_identifier(
                (DOMAIN, old_identifier), parent_entry.entry_id
            )
            if old_device:
                # Move the existing registry device so its area, name and
                # device id survive the service-group migration.
                registry.async_update_device(
                    old_device.id,
                    new_config_entry_id=group_entry.entry_id,
                    new_config_subentry_id=subentry_id,
                )
            else:
                registry.async_get_or_create(
                    config_entry_id=group_entry.entry_id,
                    config_subentry_id=subentry_id,
                    identifiers={(DOMAIN, old_identifier)},
                    name=str(label),
                    manufacturer="Ubiquiti",
                    model=(record.get("model") or "UniFi Talk Phone") if is_phone_group else "UniFi Talk User",
                )
            entities: list[SensorEntity]
            if is_phone_group:
                entities = [
                    TalkPhoneSensor(coordinator, parent_entry, key, old_identifier)
                ]
                entities.extend(
                    TalkPhoneDetailSensor(
                        coordinator, parent_entry, key, field, old_identifier
                    )
                    for field in ("person", "phone_line", "extension")
                )
            else:
                entities = [TalkUserSensor(coordinator, parent_entry, key, old_identifier)]
            entities_by_subentry[subentry_id] = entities
        for subentry_id, entities in entities_by_subentry.items():
            async_add_entities(entities, config_subentry_id=subentry_id)

        if is_phone_group or users_refresh_ok:
            for subentry in list(group_entry.subentries.values()):
                subentry_id = subentry.subentry_id
                if (
                    subentry.subentry_type != subentry_type
                    or subentry_id in present_subentry_ids
                ):
                    missing_polls.pop(subentry_id, None)
                    continue

                missing_polls[subentry_id] = missing_polls.get(subentry_id, 0) + 1
                if missing_polls[subentry_id] < MISSING_RECORD_CONFIRMATIONS:
                    continue

                record_type = "phone" if is_phone_group else "user"
                _LOGGER.info(
                    "Removing Talk %s %s after %s consecutive successful refreshes without it",
                    record_type,
                    subentry.title,
                    MISSING_RECORD_CONFIRMATIONS,
                )
                # Home Assistant clears the subentry's entity and device registry
                # records when the subentry is removed.
                hass.config_entries.async_remove_subentry(group_entry, subentry_id)
                known.discard(subentry_id)
                active.discard(subentry_id)
                missing_polls.pop(subentry_id, None)

        # Remove only the empty virtual group devices created by v2.0.11.
        # Physical phones and users are moved in place above, preserving their
        # registry IDs and user-assigned areas.
        entity_registry = er.async_get(hass)
        legacy_identifiers = {
            f"{parent_entry.entry_id}_phones",
            f"{parent_entry.entry_id}_users",
            f"{parent_entry.entry_id}_system",
        }
        for identifier in legacy_identifiers:
            legacy = registry.async_get_device_by_identifier(
                (DOMAIN, identifier), parent_entry.entry_id
            )
            if legacy and not er.async_entries_for_device(entity_registry, legacy.id):
                registry.async_remove_device(legacy.id)

    add_records()
    group_entry.async_on_unload(coordinator.async_add_listener(add_records))


class _TalkSensor(CoordinatorEntity[UniFiTalkCoordinator], SensorEntity):
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: UniFiTalkCoordinator,
        entry: ConfigEntry,
        key: str,
        name: str,
        device_entry: ConfigEntry | None = None,
    ) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_name = name
        device_entry = device_entry or entry
        is_call_log_service = device_entry.data.get(CONF_SERVICE_KIND) == SERVICE_CALL_LOGS
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry.entry_id}_call_logs" if is_call_log_service else device_entry.entry_id)},
            name="Call logs" if is_call_log_service else "UniFi Talk system",
            manufacturer="Ubiquiti",
            model="UniFi Talk Call logs" if is_call_log_service else "System",
            entry_type=DeviceEntryType.SERVICE,
        )


class TalkCallSensor(_TalkSensor):
    """Most recent call, updated through polling."""

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry, "latest_call", "Letzter Anruf")

    @property
    def native_value(self):
        calls = self.coordinator.data["calls"]
        if not calls:
            return "Keine Anrufe"
        call = calls[0]
        caller = _get(call, "from", "caller", "from_number", "caller_number")
        return resolve_contact_name(self.coordinator.data["contact_map"], caller) or caller or "Unbekannt"

    @property
    def extra_state_attributes(self):
        calls = self.coordinator.data["calls"]
        if not calls:
            return {"call_count": 0}
        call = calls[0]
        caller = _get(call, "from", "caller", "from_number", "caller_number")
        return {
            "call_count": len(calls),
            "uuid": _get(call, "uuid", "id"),
            "caller_number": caller,
            "caller_name": resolve_contact_name(self.coordinator.data["contact_map"], caller),
            "to": _get(call, "to", "callee", "to_number", "callee_number"),
            "direction": call.get("direction"),
            "status": call.get("status"),
            "time": _get(call, "time", "timestamp", "start_time"),
            "duration": call.get("duration"),
        }


class TalkCallLogsSensor(_TalkSensor):
    """Recent call-log records returned by the Talk API."""

    _attr_native_unit_of_measurement = "Anrufe"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:phone-log"

    def __init__(self, coordinator, entry, device_entry=None) -> None:
        super().__init__(coordinator, entry, "call_logs", "Anrufe", device_entry)

    @property
    def native_value(self):
        return len(self.coordinator.data.get("calls", []))

    @property
    def extra_state_attributes(self):
        calls = []
        formatted_entries = []
        for call in self.coordinator.data.get("calls", []):
            caller = _get(call, "from", "caller", "from_number", "caller_number")
            call_time = _get(call, "time", "timestamp", "start_time")
            status = call.get("status")
            duration = call.get("duration")
            calls.append({
                "uuid": _get(call, "uuid", "id"),
                "caller_number": caller,
                "caller_name": resolve_contact_name(self.coordinator.data["contact_map"], caller),
                "to": _get(call, "to", "callee", "to_number", "callee_number"),
                "direction": call.get("direction"),
                "status": status,
                "time": call_time,
                "duration": duration,
            })
            formatted_entries.append(
                f"{call_time}  FROM: {caller}  STATUS: {status}  DURATION: {duration}s"
            )
        return {
            "calls": calls,
            "formatted_entries": formatted_entries,
            "page_size": len(calls),
        }


class TalkSystemSensor(_TalkSensor):
    """UniFi Talk version and safe system information."""

    _attr_icon = "mdi:information-outline"

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry, "system_info", "Talk-Systeminfo")

    @property
    def native_value(self):
        info = self.coordinator.data.get("info")
        if not isinstance(info, dict):
            return None
        return _get(info, "version", "talk_version", "app_version")

    @property
    def extra_state_attributes(self):
        info = self.coordinator.data.get("info")
        if not isinstance(info, dict):
            return {}
        return {
            "version": _get(info, "version", "talk_version", "app_version"),
            "region": _get(info, "region", "region_code"),
            "feature_flags": _get(info, "feature_flags", "features"),
            "system_identity": _get(info, "system_identity", "identity", "system_id", "system"),
        }


class TalkDevicesSensor(_TalkSensor):
    """Number of adopted Talk devices."""

    _attr_native_unit_of_measurement = "Geräte"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry, "device_count", "Telefoniegeräte")

    @property
    def native_value(self):
        return len(self.coordinator.data["devices"])

    @property
    def extra_state_attributes(self):
        devices = self.coordinator.data["devices"]
        return {"devices": [
            {"name": _get(device, "name", "display_name", "mac"), "model": device.get("model"),
             "state": _get(device, "state", "status"), "mac": device.get("mac")}
            for device in devices
        ], "talk_version": self.coordinator.data["info"].get("version") if isinstance(self.coordinator.data["info"], dict) else None}


class TalkUsersSensor(_TalkSensor):
    """Count Talk users and expose their non-sensitive assignment fields."""

    _attr_native_unit_of_measurement = "Benutzer"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:account-multiple"

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry, "talk_users", "Talk-Benutzer")

    @property
    def native_value(self):
        return len(self.coordinator.data.get("users", []))

    @property
    def extra_state_attributes(self):
        users = []
        for user in self.coordinator.data.get("users", []):
            if not isinstance(user, dict):
                continue
            name = _get(user, "full_name", "fullName", "display_name", "displayName", "name")
            if not name:
                first = _get(user, "first_name", "firstName")
                last = _get(user, "last_name", "lastName")
                name = " ".join(str(part).strip() for part in (first, last) if part and str(part).strip())
            users.append({
                "name": name or "Unbekannt",
                "user_id": _get(user, "unique_id", "ulp_id", "uuid", "user_uuid", "user_id"),
                "extension": _get(user, "ext", "extension"),
                "phone_number": _get(user, "did", "phone_number"),
            })
        return {"users": users}


class TalkUserSensor(_TalkSensor):
    """One entity per Talk user, including phones assigned to that user."""

    _attr_icon = "mdi:account-voice"

    def __init__(self, coordinator, entry, user_key: str, device_identifier: str) -> None:
        super().__init__(coordinator, entry, f"talk_user_{user_key}", "Talk-Benutzer")
        self._user_key = user_key
        user = self._user or {}
        user_name = user.get("name") or user.get("extension") or user_key
        self._attr_suggested_object_id = f"unifi_talk_benutzer_{slugify(str(user_name))}"
        self._user_device_identifier = device_identifier
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, self._user_device_identifier)},
            name=f"Talk-Benutzer {user.get('name', user_key)}",
            manufacturer="Ubiquiti",
            model="UniFi Talk User",
        )

    @property
    def _user(self) -> dict | None:
        return next((
            user for user in self.coordinator.data.get("users", [])
            if str(user.get("user_id", "")).lower() == self._user_key
        ), None)

    @property
    def native_value(self):
        user = self._user
        if user is None:
            return None
        return user.get("extension") or user.get("name")

    @property
    def name(self) -> str:
        user = self._user
        return f"Talk-Benutzer {user.get('name')}" if user else "Talk-Benutzer"

    @property
    def extra_state_attributes(self):
        user = self._user
        if user is None:
            return {}
        user_id = str(user.get("user_id", "")).lower()
        extension = str(user.get("extension", "")).lstrip("0")
        user_macs = {str(mac).lower() for mac in user.get("device_macs", [])}
        assigned_devices = []
        for device in self.coordinator.data.get("devices", []):
            device_ids = {
                str(device.get(key)).lower()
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
            device_ext = str(device.get("ext") or device.get("extension") or "").lstrip("0")
            device_mac = str(device.get("mac", "")).lower()
            if (user_id and user_id in device_ids) or (extension and extension == device_ext) or (device_mac and device_mac in user_macs):
                assigned_devices.append({
                    "name": _get(device, "display_name", "name", "mac"),
                    "model": device.get("model"),
                    "mac": device.get("mac"),
                    "extension": _get(device, "ext", "extension"),
                    "ip": _get(device, "ip", "con_ip"),
                    "sip_registered": device.get("sip_reg"),
                })
        return {
            "user_id": user.get("user_id"),
            "extension": user.get("extension"),
            "phone_number": user.get("phone_number"),
            "assigned_device_count": len(assigned_devices),
            "assigned_devices": assigned_devices,
        }


class TalkPhoneDetailSensor(CoordinatorEntity[UniFiTalkCoordinator], SensorEntity):
    """A separate person, line, or extension sensor for a Talk phone."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator, entry, key: str, field: str, device_identifier: str,
    ) -> None:
        super().__init__(coordinator)
        self._key = key
        self._field = field
        self._attr_unique_id = f"{entry.entry_id}_phone_{key}_{field}"
        self._attr_name = {
            "person": "Person",
            "phone_line": "Phone line",
            "extension": "Extension",
        }[field]
        phone_name = _get(self._device or {}, "name", "display_name", "mac") or key
        self._attr_suggested_object_id = f"unifi_talk_{slugify(str(phone_name))}_{field}"
        self._attr_icon = {
            "person": "mdi:account",
            "phone_line": "mdi:phone",
            "extension": "mdi:dialpad",
        }[field]
        device = self._device
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_identifier)},
            name=_get(device or {}, "display_name", "name", "mac") or key,
            manufacturer="Ubiquiti",
            model=(device or {}).get("model") or "UniFi Talk Phone",
        )

    @property
    def _device(self) -> dict | None:
        return next(
            (device for device in self.coordinator.data["devices"] if device_key(device) == self._key),
            None,
        )

    @property
    def native_value(self):
        device = self._device
        if device is None:
            return None
        if self._field == "person":
            user = resolve_talk_user(device, self.coordinator.data.get("users", []))
            return user.get("name") if user else resolve_device_user(device, self.coordinator.data["user_map"])
        if self._field == "phone_line":
            # `/devices` provides the phone's primary DID directly. Prefer
            # this before assignment-map and extension fallbacks.
            device_phone_number = device.get("phone_number")
            if device_phone_number is not None and str(device_phone_number).strip():
                return str(device_phone_number).strip()
            phone_line = resolve_phone_line(device, self.coordinator.data.get("phone_line_map", {}))
            if phone_line:
                return phone_line
            user = resolve_talk_user(device, self.coordinator.data.get("users", []))
            user_line = user.get("phone_number") if user else None
            if user_line is not None and str(user_line).strip():
                return str(user_line).strip()
            return None
        return _get(device, "ext", "extension")

    @property
    def extra_state_attributes(self):
        """Expose safe input fields to diagnose DID resolution."""
        if self._field != "phone_line":
            return {}
        device = self._device
        if device is None:
            return {"device_record_found": False}
        return {
            "device_record_found": True,
            "api_phone_number": device.get("phone_number"),
            "api_phone_numbers": device.get("phone_numbers"),
            "api_user_line": device.get("user_line"),
            "api_user_line2": device.get("user_line2"),
            "api_extension": _get(device, "ext", "extension"),
            "resolved_phone_line": self.native_value,
        }


class TalkPhoneSensor(CoordinatorEntity[UniFiTalkCoordinator], SensorEntity):
    """Status and diagnostic attributes for one adopted Talk device."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: UniFiTalkCoordinator, entry: ConfigEntry, key: str,
        device_identifier: str,
    ) -> None:
        super().__init__(coordinator)
        self._key = key
        self._attr_unique_id = f"{entry.entry_id}_phone_{key}"
        device = self._device
        label = _get(device or {}, "name", "display_name", "mac") or key
        self._attr_name = "Status"
        self._attr_suggested_object_id = f"unifi_talk_{slugify(str(label))}_status"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_identifier)},
            name=f"{label}",
            manufacturer="Ubiquiti",
            model=(device or {}).get("model") or "UniFi Talk Phone",
        )

    @property
    def _device(self) -> dict | None:
        return next(
            (device for device in self.coordinator.data["devices"] if device_key(device) == self._key),
            None,
        )

    @property
    def available(self) -> bool:
        return super().available and self._device is not None

    @property
    def native_value(self):
        device = self._device
        if device is None:
            return None
        status = _get(device, "status", "state", "con_status")
        if status is not None:
            return str(status)
        sip_registered = device.get("sip_reg")
        if sip_registered is not None:
            return "registered" if sip_registered else "not_registered"
        return "unknown"

    @property
    def extra_state_attributes(self):
        device = self._device
        if device is None:
            return {}
        # Whitelist descriptive fields; Talk device objects can also contain keys
        # and credentials that should never be copied into HA state attributes.
        return {
            "model": device.get("model"),
            "mac": device.get("mac"),
            "ip": _get(device, "ip", "con_ip"),
            "firmware": _get(device, "version", "firmware_version"),
            "last_seen": device.get("last_seen"),
            "extension": _get(device, "ext", "extension"),
            "user": resolve_device_user(device, self.coordinator.data["user_map"])
            or _get(device, "user_name", "user", "user_id", "user_uuid"),
            "user_id": _get(device, "user_id", "user_uuid", "assigned_user_id"),
            "sip_registered": device.get("sip_reg"),
            "uptime": device.get("uptime"),
        }
