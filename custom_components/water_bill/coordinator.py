"""Fetch rate tables at low frequency; retain validated local data on errors."""
from datetime import timedelta
from dataclasses import replace
import json
import logging
from pathlib import Path

import aiohttp
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .model import Tariff, ensure_safe_update
from .providers import PROVIDERS

_LOGGER = logging.getLogger(__name__)
MAX_BODY = 1_048_576

def load_bundle(region: str) -> Tariff:
    provider = PROVIDERS[region]
    raw = json.loads((Path(__file__).parent / "tariffs" / (region + ".json")).read_text(encoding="utf-8"))
    tariff = Tariff.from_dict(raw)
    if (tariff.region, tariff.source) != (provider.region, provider.source):
        raise ValueError("Bundled tariff identity mismatch")
    if tariff.levy_source != getattr(provider, "levy_source", None):
        raise ValueError("Bundled water fund source mismatch")
    return tariff

async def _fetch_text(session, url):
    async with session.get(url, timeout=aiohttp.ClientTimeout(total=15),
                           allow_redirects=False, headers={"Accept":"text/html"}) as response:
        if response.status != 200:
            raise ValueError(f"Unexpected HTTP status {response.status}")
        chunks = bytearray()
        async for chunk in response.content.iter_chunked(32768):
            chunks.extend(chunk)
            if len(chunks) > MAX_BODY:
                raise ValueError("Tariff response exceeds size limit")
        return chunks.decode(response.charset or "utf-8", errors="strict")

class RateCoordinator(DataUpdateCoordinator):
    def __init__(self, hass, entry, region):
        super().__init__(hass, _LOGGER, name=f"{DOMAIN}:{region}",
                         config_entry=entry, update_interval=timedelta(days=1))
        self.provider = PROVIDERS[region]
        self.store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        self.tariff = None
        self.last_success = None
        self.status = "bundled"
        self.error = None

    async def async_load(self):
        self.tariff = await self.hass.async_add_executor_job(load_bundle, self.provider.region)
        try:
            saved = await self.store.async_load()
            if saved:
                cached = Tariff.from_dict(saved["tariff"])
                ensure_safe_update(self.tariff, cached, dt_util.now().date())
                self.tariff = cached
                self.last_success = saved.get("last_success")
                self.status = "cached"
        except (ValueError, KeyError, TypeError, OSError):
            _LOGGER.warning("Water tariff cache is invalid; using bundled data")

    async def _async_update_data(self):
        self.error = None
        try:
            session = async_get_clientsession(self.hass)
            document = await _fetch_text(session, self.provider.source)
            today = dt_util.now().date()
            candidate = await self.hass.async_add_executor_job(self.provider.parse, document, today)
            levy_url = getattr(self.provider, "levy_source", None)
            if levy_url:
                levy_document = await _fetch_text(session, levy_url)
                rate = await self.hass.async_add_executor_job(self.provider.parse_levy, levy_document)
                candidate = replace(candidate, levy_rate=rate, levy_source=levy_url)
            ensure_safe_update(self.tariff, candidate, today)
            checked = dt_util.now().isoformat()
            await self.store.async_save({"tariff": candidate.to_dict(), "last_success": checked})
            self.tariff = candidate
            self.last_success = checked
            self.status = "verified"
        except (aiohttp.ClientError, TimeoutError, UnicodeError, LookupError, ValueError,
                KeyError, TypeError, OSError) as exc:
            self.status = "stale"
            self.error = str(exc)[:180]
            _LOGGER.warning("Tariff refresh failed for %s: %s; keeping previous rates",
                            self.provider.region, self.error)
        # Always expose the last complete rate set; tariff status is visible.
        return self.tariff
