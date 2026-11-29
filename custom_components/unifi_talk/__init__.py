"""Unofficial UniFi Talk integration for Home Assistant."""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry, ConfigEntryState, SOURCE_IMPORT
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from .const import (
    CONF_PARENT_ENTRY_ID,
    CONF_SERVICE_KIND,
    DOMAIN,
    PLATFORMS,
    SERVICE_PHONES,
    SERVICE_USERS,
    SERVICE_CALL_LOGS,
)
from .coordinator import UniFiTalkCoordinator


async def _ensure_service_entries(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Create the Phones, Users, and Call logs services on the integration page."""
    existing = {
        group.data.get(CONF_SERVICE_KIND)
        for group in hass.config_entries.async_entries(DOMAIN)
        if group.data.get(CONF_PARENT_ENTRY_ID) == entry.entry_id
    }
    for kind in (SERVICE_PHONES, SERVICE_USERS, SERVICE_CALL_LOGS):
        if kind in existing:
            continue
        await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": SOURCE_IMPORT},
            data={CONF_SERVICE_KIND: kind, CONF_PARENT_ENTRY_ID: entry.entry_id},
        )


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up the system service or one of its device-group services."""
    data = hass.data.setdefault(DOMAIN, {})
    service_kind = entry.data.get(CONF_SERVICE_KIND)
    if service_kind:
        parent_id = entry.data[CONF_PARENT_ENTRY_ID]
        parent_entry = hass.config_entries.async_get_entry(parent_id)
        if parent_entry is None or parent_id not in data:
            raise ConfigEntryNotReady("Waiting for the UniFi Talk system entry")
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
        return True

    coordinator = UniFiTalkCoordinator(hass, entry)
    try:
        await coordinator.async_config_entry_first_refresh()
    except Exception as err:
        raise ConfigEntryNotReady(f"Could not connect to UniFi Talk: {err}") from err
    data[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await _ensure_service_entries(hass, entry)

    # When the system entry is reloaded, its group platforms are unloaded with
    # it and then set up again against this fresh coordinator.
    reload_ids = data.pop("_reload_groups", set())
    for group_id in reload_ids:
        group = hass.config_entries.async_get_entry(group_id)
        if group is None:
            continue
        if group.state is ConfigEntryState.LOADED:
            await hass.config_entries.async_reload(group_id)
        else:
            await hass.config_entries.async_setup(group_id)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a service, keeping the shared coordinator owned by the system."""
    if entry.data.get(CONF_SERVICE_KIND):
        return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

    data = hass.data.get(DOMAIN, {})
    groups = [
        group
        for group in hass.config_entries.async_entries(DOMAIN)
        if group.data.get(CONF_PARENT_ENTRY_ID) == entry.entry_id
    ]
    unloaded_groups = set()
    for group in groups:
        if await hass.config_entries.async_unload_platforms(group, PLATFORMS):
            unloaded_groups.add(group.entry_id)
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False

    coordinator = data.pop(entry.entry_id, None)
    if coordinator is not None:
        await coordinator.async_close()
    if unloaded_groups:
        data["_reload_groups"] = unloaded_groups
    return True


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove the managed service entries with the system entry."""
    if entry.data.get(CONF_SERVICE_KIND):
        return
    for group in hass.config_entries.async_entries(DOMAIN):
        if group.data.get(CONF_PARENT_ENTRY_ID) == entry.entry_id:
            await hass.config_entries.async_remove(group.entry_id)
