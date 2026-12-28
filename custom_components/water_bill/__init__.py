"""Home Assistant integration entry points."""
from .const import CONF_REGION
import logging

_LOGGER = logging.getLogger(__name__)

PLATFORMS = ["sensor"]

async def async_setup_entry(hass, entry):
    from .coordinator import RateCoordinator
    coordinator = RateCoordinator(hass, entry, entry.data[CONF_REGION])
    await coordinator.async_load()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_reload))
    return True

async def _reload(hass, entry):
    await hass.config_entries.async_reload(entry.entry_id)

async def async_unload_entry(hass, entry):
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

async def async_migrate_entry(hass, entry):
    """Convert previous config entries without assuming their meter period or tariff."""
    if entry.version == 2:
        return True
    if entry.version != 1:
        _LOGGER.error("Unsupported water_bill config version %s", entry.version)
        return False
    from .migration import migrate_legacy
    try:
        converted = migrate_legacy(dict(entry.data), dict(entry.options))
    except ValueError as exc:
        _LOGGER.error("Water Bill legacy entry could not be migrated: %s", exc)
        return False
    hass.config_entries.async_update_entry(entry, data=converted, options={}, version=2)
    return True
