"""Sensors for UniFi Talk."""
from __future__ import annotations

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import (
    UniFiTalkCoordinator,
    device_key,
    resolve_contact_name,
    resolve_device_user,
    resolve_talk_user,
)


def _get(record: dict, *keys: str):
    for key in keys:
        if record.get(key) is not None:
            return record[key]
    return None


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities) -> None:
    coordinator: UniFiTalkCoordinator = hass.data[DOMAIN][entry.entry_id]
    known_devices: set[str] = set()
    known_users: set[str] = set()

    def add_new_entities() -> None:
        entities = []
        for user in coordinator.data.get("users", []):
            user_id = user.get("user_id")
            if not user_id:
                continue
            key = str(user_id).lower()
            if key not in known_users:
                known_users.add(key)
                entities.append(TalkUserSensor(coordinator, entry, key))
        for device in coordinator.data["devices"]:
            key = device_key(device)
            if key and key not in known_devices:
                known_devices.add(key)
                entities.append(TalkPhoneSensor(coordinator, entry, key))
                entities.extend(
                    TalkPhoneDetailSensor(coordinator, entry, key, field)
                    for field in ("person", "phone_line", "extension")
                )
        if entities:
            async_add_entities(entities)

    async_add_entities([
        TalkCallSensor(coordinator, entry),
        TalkDevicesSensor(coordinator, entry),
        TalkUsersSensor(coordinator, entry),
    ])
    add_new_entities()
    entry.async_on_unload(coordinator.async_add_listener(add_new_entities))


class _TalkSensor(CoordinatorEntity[UniFiTalkCoordinator], SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator: UniFiTalkCoordinator, entry: ConfigEntry, key: str, name: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_name = name
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=f"UniFi Talk ({entry.data['host']})",
            manufacturer="Ubiquiti",
            model="UniFi Talk",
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


class TalkDevicesSensor(_TalkSensor):
    """Number of adopted Talk devices."""

    _attr_native_unit_of_measurement = "Geräte"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry, "device_count", "Telefoniegeräte")
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry.entry_id}_phones")},
            name="Phones",
            manufacturer="Ubiquiti",
            model="UniFi Talk Phones",
            via_device=(DOMAIN, entry.entry_id),
        )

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
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry.entry_id}_users")},
            name="Users",
            manufacturer="Ubiquiti",
            model="UniFi Talk Users",
            via_device=(DOMAIN, entry.entry_id),
        )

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

    def __init__(self, coordinator, entry, user_key: str) -> None:
        super().__init__(coordinator, entry, f"talk_user_{user_key}", "Talk-Benutzer")
        self._user_key = user_key
        self._host = entry.data["host"]
        user = self._user or {}
        self._user_device_identifier = f"{self._host}_talk_user_{user_key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, self._user_device_identifier)},
            name=f"Talk-Benutzer {user.get('name', user_key)}",
            manufacturer="Ubiquiti",
            model="UniFi Talk User",
            via_device=(DOMAIN, f"{entry.entry_id}_users"),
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

    def __init__(self, coordinator, entry, key: str, field: str) -> None:
        super().__init__(coordinator)
        self._key = key
        self._field = field
        self._attr_unique_id = f"{entry.entry_id}_phone_{key}_{field}"
        self._attr_name = {
            "person": "Person",
            "phone_line": "Phone line",
            "extension": "Extension",
        }[field]
        self._attr_icon = {
            "person": "mdi:account",
            "phone_line": "mdi:phone",
            "extension": "mdi:dialpad",
        }[field]
        self._host = entry.data["host"]
        device = self._device
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{self._host}_{key}")},
            name=_get(device or {}, "display_name", "name", "mac") or key,
            manufacturer="Ubiquiti",
            model=(device or {}).get("model") or "UniFi Talk Phone",
            via_device=(DOMAIN, f"{entry.entry_id}_phones"),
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
            phone_line = _get(device, "phone_number", "did", "line", "line_number")
            if phone_line is not None:
                return phone_line
            user = resolve_talk_user(device, self.coordinator.data.get("users", []))
            return user.get("phone_number") if user else None
        return _get(device, "ext", "extension")


class TalkPhoneSensor(CoordinatorEntity[UniFiTalkCoordinator], SensorEntity):
    """Status and diagnostic attributes for one adopted Talk device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: UniFiTalkCoordinator, entry: ConfigEntry, key: str) -> None:
        super().__init__(coordinator)
        self._key = key
        self._host = entry.data["host"]
        self._attr_unique_id = f"{entry.entry_id}_phone_{key}"
        device = self._device
        label = _get(device or {}, "name", "display_name", "mac") or key
        self._attr_name = "Status"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{self._host}_{key}")},
            name=f"{label}",
            manufacturer="Ubiquiti",
            model=(device or {}).get("model") or "UniFi Talk Phone",
            via_device=(DOMAIN, f"{entry.entry_id}_phones"),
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
