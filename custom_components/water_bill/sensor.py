"""Estimates driven by a billing-period volume sensor, with visible tariff metadata."""
from decimal import Decimal
from homeassistant.components.sensor import SensorEntity, SensorDeviceClass
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.core import callback
from homeassistant.util import dt as dt_util
from datetime import timedelta

from .const import (DOMAIN, CONF_REGION, CONF_SOURCE, CONF_CATEGORY, CONF_DIAMETER,
                    CONF_BASE_OVERRIDE, CONF_SEWER, CONF_LEVY, CONF_NEEDS_REVIEW,
                    CONF_MODE, MODE_PERIOD, CONF_READING_DAY)
from .model import calculate, usage_m3, D
from .providers import PROVIDERS

COSTS = {
    "water": "상수도 사용요금", "sewer": "하수도 사용요금", "base": "기본요금",
    "levy": "물이용부담금", "subtotal": "수도요금 소계 (물이용부담금 제외)",
    "total": "현재 예상 수도요금", "forecast": "검침 종료 예상 수도요금",
    "previous": "직전 사용량 환산 요금 (현재 요율)",
}

async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = entry.runtime_data
    settings = {**entry.data, **entry.options}
    async_add_entities([BillSensor(coordinator, entry.entry_id, settings, key)
                        for key in (*COSTS, "billing_volume", "tariff_status")])

class BillSensor(CoordinatorEntity, SensorEntity):
    _attr_should_poll = False
    _attr_has_entity_name = True

    def __init__(self, coordinator, entry_id, settings, key):
        super().__init__(coordinator)
        self.settings = settings
        self.key = key
        self.source = settings[CONF_SOURCE]
        self.meter = coordinator.meter
        self._attr_unique_id = f"{entry_id}_{'total_bill' if key == 'total' else key}"
        self._attr_name = COSTS.get(key, "검침 기간 사용량" if key == "billing_volume" else "수도요금표 상태")
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry_id)},
            "name": f"{PROVIDERS[settings[CONF_REGION]].name} 수도요금",
            "manufacturer": "Water Bill KR",
        }
        if key in COSTS:
            self._attr_device_class = SensorDeviceClass.MONETARY
            self._attr_native_unit_of_measurement = "KRW"
            # Deliberately no total/total_increasing class: billing cycles reset.
        elif key == "billing_volume":
            self._attr_device_class = SensorDeviceClass.WATER
            self._attr_native_unit_of_measurement = "m³"

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        if self.meter is not None:
            self.async_on_remove(self.meter.listen(self._clock_changed))
        else:
            self.async_on_remove(async_track_state_change_event(
                self.hass, [self.source], self._source_changed))
        if self.key == "forecast":
            self.async_on_remove(async_track_time_interval(
                self.hass, self._clock_changed, timedelta(hours=1)))

    @callback
    def _source_changed(self, event):
        self.async_write_ha_state()

    @callback
    def _clock_changed(self, now=None):
        self.async_write_ha_state()

    def _optional(self, key):
        value = D(str(self.settings[key]))
        return None if value == -1 else value

    def _volume(self, state):
        if self.meter is not None:
            if (not self.meter.valid or self.meter.period is None
                    or self.meter.period.start != self.meter.bounds[0].date()):
                raise ValueError("Meter unavailable")
            return self.meter.period.volume
        if state is None:
            raise ValueError("Source missing")
        return usage_m3(state.state, state.attributes.get("unit_of_measurement", ""))

    def _levy(self):
        configured = self._optional(CONF_LEVY)
        if configured is not None:
            return configured
        value = self.coordinator.data.levy_rate
        return None if value is None else D(value)

    def _charge(self, volume):
        return calculate(self.coordinator.data, volume,
                         self.settings[CONF_CATEGORY], self.settings[CONF_DIAMETER],
                         self._optional(CONF_BASE_OVERRIDE), self.settings[CONF_SEWER],
                         self._levy())

    @property
    def native_value(self):
        if self.key == "tariff_status":
            return "review_required" if self.settings.get(CONF_NEEDS_REVIEW) else self.coordinator.status
        if self.settings.get(CONF_NEEDS_REVIEW):
            return None
        state = self.hass.states.get(self.source)
        try:
            volume = self._volume(state)
            if self.key == "billing_volume":
                return volume
            if self.key == "previous":
                if self.meter is not None:
                    previous = self.meter.period.previous
                    if previous is None:
                        return None
                else:
                    previous = usage_m3(state.attributes.get("last_period"), state.attributes.get("unit_of_measurement", ""))
                return self._charge(previous)["total"]
            if self.key == "forecast":
                if self.meter is not None:
                    if not self.meter.period.complete:
                        return None
                    start, end = self.meter.bounds
                else:
                    start = dt_util.parse_datetime(str(state.attributes.get("last_reset")))
                    end = dt_util.parse_datetime(str(state.attributes.get("next_reset")))
                if start is None or end is None or start.tzinfo is None or end.tzinfo is None:
                    return None
                start, end = dt_util.as_utc(start), dt_util.as_utc(end)
                now = dt_util.utcnow()
                elapsed = (now - start).total_seconds()
                duration = (end - start).total_seconds()
                if elapsed < 86400 or elapsed >= duration:
                    return None
                volume *= D(str(duration)) / D(str(elapsed))
                return self._charge(volume)["total"]
            return self._charge(volume)[self.key]
        except (ValueError, KeyError, TypeError, ArithmeticError, AttributeError):
            return None

    @property
    def available(self):
        return self.coordinator.data is not None and self.native_value is not None

    @property
    def extra_state_attributes(self):
        tariff = self.coordinator.data
        if tariff is None:
            return {}
        attrs = {
            "region": self.settings[CONF_REGION],
            "source_entity": self.source,
            "rate_source": tariff.source,
            "effective_dates": tariff.effective,
            "rate_status": self.coordinator.status,
            "last_successful_scrape": self.coordinator.last_success,
            "estimate_only": True,
            "configuration_review_required": self.settings.get(CONF_NEEDS_REVIEW, False),
        }
        attrs["billing_mode"] = self.settings.get(CONF_MODE, MODE_PERIOD)
        if self.meter is not None:
            start, end = self.meter.bounds
            period = self.meter.period
            valid = self.meter.valid and period is not None and period.start == start.date()
            attrs.update({
                "reading_day": self.settings.get(CONF_READING_DAY, 1),
                "period_start": start.isoformat(),
                "next_reading": end.isoformat(),
                "period_complete": bool(valid and period.complete),
                "billing_status": "complete" if valid and period.complete else ("partial" if valid else "unavailable"),
                "meter_error": self.meter.error,
            })
        elif state := self.hass.states.get(self.source):
            attrs.update({"period_start": state.attributes.get("last_reset"),
                          "next_reading": state.attributes.get("next_reset")})
        if self.key == "tariff_status":
            attrs.update({"refresh_error": self.coordinator.error,
                          "water_tiers": tariff.to_dict()["water"],
                          "sewer_tiers": tariff.to_dict()["sewer"],
                          "base_charges": tariff.base,
                          "levy_rate": None if self._levy() is None else float(self._levy()),
                          "levy_source": tariff.levy_source,
                          "levy_status": "user_configured" if self._optional(CONF_LEVY) is not None else ("official_auto" if self._levy() is not None else "unknown")})
        return attrs
