"""Home Assistant integration entry points."""
from .const import CONF_REGION, CONF_MODE, MODE_TOTAL
import logging

_LOGGER = logging.getLogger(__name__)

PLATFORMS = ["sensor"]

async def async_setup_entry(hass, entry):
    from .coordinator import RateCoordinator
    coordinator = RateCoordinator(hass, entry, entry.data[CONF_REGION])
    await coordinator.async_load()
    await coordinator.async_config_entry_first_refresh()
    settings = {**entry.data, **entry.options}
    coordinator.meter = None
    if settings.get(CONF_MODE) == MODE_TOTAL and not settings.get("needs_review", False):
        from .meter import BillingMeter
        coordinator.meter = BillingMeter(hass, entry, settings)
        await coordinator.meter.async_start()
    entry.runtime_data = coordinator
    try:
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except Exception:
        if coordinator.meter is not None:
            await coordinator.meter.async_stop()
        raise
    entry.async_on_unload(entry.add_update_listener(_reload))
    return True

async def _reload(hass, entry):
    await hass.config_entries.async_reload(entry.entry_id)

async def async_unload_entry(hass, entry):
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded and entry.runtime_data.meter is not None:
        await entry.runtime_data.meter.async_stop()
    return unloaded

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
