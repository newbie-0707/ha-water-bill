"""Track a manually selected reading day using HA's local timezone and storage."""
from datetime import timedelta
import logging

from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import callback
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_change
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .billing import MeterPeriod, observe, period_bounds
from .const import DOMAIN, CONF_SOURCE, CONF_READING_DAY, CONF_INITIAL_USAGE, CONF_SEED_PERIOD, CONF_SEED_TOTAL
from .model import D, usage_m3

_LOGGER = logging.getLogger(__name__)


class BillingMeter:
    def __init__(self, hass, entry, settings):
        self.hass = hass
        self.source = settings[CONF_SOURCE]
        self.day = int(settings.get(CONF_READING_DAY, 1))
        initial = D(str(settings.get(CONF_INITIAL_USAGE, -1)))
        self.initial = None if initial == -1 else initial
        self.seed_period = settings.get(CONF_SEED_PERIOD)
        self.seed_total = settings.get(CONF_SEED_TOTAL)
        self.store = Store(hass, 1, f"{DOMAIN}.billing.{entry.entry_id}")
        self.period: MeterPeriod | None = None
        self.valid = False
        self.error = None
        self._listeners = set()
        self._unsubs = []
        self._seed_pending = True
        self._started = None
        self._stopped = False
        self._unsub_shutdown = None

    @property
    def fingerprint(self):
        return {"source": self.source, "reading_day": self.day,
                "timezone": self.hass.config.time_zone}

    @property
    def bounds(self):
        return period_bounds(dt_util.now(), self.day)

    def _dump(self):
        return {"settings": self.fingerprint, "period": self.period.dump() if self.period else None}

    async def async_start(self):
        try:
            saved = await self.store.async_load()
            if saved and saved.get("settings") == self.fingerprint and saved.get("period"):
                self.period = MeterPeriod.load(saved["period"])
                self._seed_pending = False
        except (ValueError, KeyError, TypeError, OSError):
            self._seed_pending = False
            _LOGGER.warning("Invalid billing meter history; starting a partial period")
        self._started = dt_util.now()
        self._sample(self._started)
        self._unsubs.extend([
            async_track_state_change_event(self.hass, [self.source], self._source_changed),
            async_track_time_change(self.hass, self._midnight, hour=0, minute=0, second=0),
        ])
        self._unsub_shutdown = self.hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, self._shutdown)

    @callback
    def listen(self, listener):
        self._listeners.add(listener)
        return lambda: self._listeners.discard(listener)

    @callback
    def _source_changed(self, event):
        self._sample(dt_util.now())

    @callback
    def _midnight(self, now):
        # Use actual wall time rather than a delayed scheduled timestamp.
        self._sample(dt_util.now())

    @callback
    def _sample(self, now):
        if self._stopped:
            return
        state = self.hass.states.get(self.source)
        old = self.period
        try:
            if state is None:
                raise ValueError("source_missing")
            if "last_period" in state.attributes and "next_reset" in state.attributes:
                raise ValueError("source_is_period_sensor")
            reading = usage_m3(state.state, state.attributes.get("unit_of_measurement", ""))
            start, _ = period_bounds(now, self.day)
            live_boundary = (self.valid and self._started < start
                             and timedelta(0) <= now - start <= timedelta(minutes=1))
            seed = self.initial if (self._seed_pending and old is None
                                    and self.seed_period == start.date().isoformat()) else None
            if seed is not None:
                anchor = D(str(self.seed_total)) if self.seed_total is not None else None
                if anchor is None or not anchor.is_finite() or reading < anchor or seed > anchor:
                    seed = None
                else:
                    seed += reading - anchor
            # Seed only in its original billing period, anchored to the original meter reading.
            self.period = observe(old, now, self.day, reading, seed, live_boundary)
            self._seed_pending = False
            self.valid = reading >= self.period.last_total
            self.error = None if self.valid else "meter_decreased"
        except (ValueError, TypeError, KeyError, ArithmeticError) as exc:
            self.valid = False
            self.error = str(exc)
        if self.period != old:
            self.store.async_delay_save(self._dump, 5)
        for listener in tuple(self._listeners):
            listener()

    async def _shutdown(self, event):
        self._unsub_shutdown = None
        await self.async_stop()

    async def async_stop(self):
        if self._stopped:
            return
        self._stopped = True
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        if self._unsub_shutdown is not None:
            self._unsub_shutdown()
            self._unsub_shutdown = None
        if self.period is not None:
            await self.store.async_save(self._dump())
