"""Sensors for UniFi Talk."""
from __future__ import annotations

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import UniFiTalkCoordinator


def _get(record: dict, *keys: str):
    for key in keys:
        if record.get(key) is not None:
            return record[key]
    return None


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities) -> None:
    coordinator: UniFiTalkCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([TalkCallSensor(coordinator, entry), TalkDevicesSensor(coordinator, entry)])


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
        return _get(call, "from", "caller", "from_number", "caller_number") or "Unbekannt"

    @property
    def extra_state_attributes(self):
        calls = self.coordinator.data["calls"]
        if not calls:
            return {"call_count": 0}
        call = calls[0]
        return {
            "call_count": len(calls),
            "uuid": _get(call, "uuid", "id"),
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
