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
)


def _get(record: dict, *keys: str):
    for key in keys:
        if record.get(key) is not None:
            return record[key]
    return None


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities) -> None:
    coordinator: UniFiTalkCoordinator = hass.data[DOMAIN][entry.entry_id]
    known_devices: set[str] = set()

    def add_new_phone_entities() -> None:
        entities = []
        for device in coordinator.data["devices"]:
            key = device_key(device)
            if key and key not in known_devices:
                known_devices.add(key)
                entities.append(TalkPhoneSensor(coordinator, entry, key))
        if entities:
            async_add_entities(entities)

    async_add_entities([
        TalkCallSensor(coordinator, entry),
        TalkDevicesSensor(coordinator, entry),
        TalkUsersSensor(coordinator, entry),
    ])
    add_new_phone_entities()
    entry.async_on_unload(coordinator.async_add_listener(add_new_phone_entities))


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
            via_device=(DOMAIN, entry.entry_id),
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
