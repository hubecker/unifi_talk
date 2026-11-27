"""Polling coordinator for UniFi Talk data."""
from __future__ import annotations

import asyncio
import logging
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
        for key in ("data", "items", "results", "call_logs", "devices"):
            value = payload.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
    return []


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
            calls_payload, devices_payload, info = await asyncio.gather(
                self.api.async_get("/proxy/talk/api/call_log?page=1"),
                self.api.async_get("/proxy/talk/api/devices"),
                self.api.async_get("/proxy/talk/api/info"),
            )
            calls = _records(calls_payload)
            if calls:
                latest = calls[0]
                call_id = latest.get("uuid") or latest.get("id")
                if self._last_call_id is not None and call_id and call_id != self._last_call_id:
                    self.hass.bus.async_fire("unifi_talk_new_call", dict(latest))
                if call_id:
                    self._last_call_id = call_id
            return {"calls": calls, "devices": _records(devices_payload), "info": info}
        except UniFiTalkApiError as err:
            raise UpdateFailed(str(err)) from err

    async def async_close(self) -> None:
        await self.api.async_close()
