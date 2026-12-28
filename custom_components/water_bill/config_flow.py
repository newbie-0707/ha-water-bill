"""UI setup and editable options. No HA config-file edits."""
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers.selector import EntitySelector, EntitySelectorConfig
from homeassistant.util import dt as dt_util
from .const import (DOMAIN, CONF_REGION, CONF_SOURCE, CONF_CATEGORY, CONF_DIAMETER,
                    CONF_BASE_OVERRIDE, CONF_SEWER, CONF_LEVY, CONF_NEEDS_REVIEW, CONF_REVIEW_CONFIRMED,
                    CONF_MODE, CONF_READING_DAY, CONF_INITIAL_USAGE, MODE_PERIOD, MODE_TOTAL, CONF_SEED_PERIOD, CONF_SEED_TOTAL)
from .coordinator import load_bundle
from .providers import PROVIDERS
from .model import D, usage_m3
from .billing import period_bounds


def _billing_settings(existing):
    fields = {
        vol.Required(CONF_MODE, default=existing.get(CONF_MODE, MODE_PERIOD)): vol.In({
            MODE_PERIOD: "사용량 센서 초기화 기준 (자동)",
            MODE_TOTAL: "누적 계량기 + 검침일 직접 지정",
        }),
        vol.Required(CONF_READING_DAY, default=existing.get(CONF_READING_DAY, 1)):
            vol.All(vol.Coerce(int), vol.Range(min=1, max=31)),
        vol.Required(CONF_INITIAL_USAGE, default=existing.get(CONF_INITIAL_USAGE, -1)):
            vol.All(vol.Coerce(float), vol.Range(min=-1, max=100000000)),
    }
    source = existing.get(CONF_SOURCE)
    field = vol.Required(CONF_SOURCE, default=source) if source else vol.Required(CONF_SOURCE)
    fields[field] = EntitySelector(EntitySelectorConfig(domain="sensor"))
    return vol.Schema(fields)


def _billing_error(hass, values, region, own_id=None):
    for entry in hass.config_entries.async_entries(DOMAIN):
        other = {**entry.data, **entry.options}
        if entry.entry_id != own_id and other.get(CONF_REGION) == region and other.get(CONF_SOURCE) == values[CONF_SOURCE]:
            return "duplicate_source"
    if values.get(CONF_MODE, MODE_PERIOD) != MODE_TOTAL:
        return None
    initial = D(str(values.get(CONF_INITIAL_USAGE, -1)))
    if not initial.is_finite() or (initial != -1 and initial < 0):
        return "invalid_initial_usage"
    state = hass.states.get(values[CONF_SOURCE])
    if state is not None:
        if "last_period" in state.attributes and "next_reset" in state.attributes:
            return "not_cumulative_meter"
        try:
            total = usage_m3(state.state, state.attributes.get("unit_of_measurement", ""))
        except ValueError:
            return "meter_unavailable"
        if initial >= 0 and initial > total:
            return "invalid_initial_usage"
    else:
        return "meter_unavailable"
    return None

def _save_seed(hass, values):
    values[CONF_SEED_PERIOD] = period_bounds(dt_util.now(), values[CONF_READING_DAY])[0].date().isoformat()
    state = hass.states.get(values[CONF_SOURCE])
    try:
        values[CONF_SEED_TOTAL] = str(usage_m3(state.state, state.attributes.get("unit_of_measurement", "")))
    except (ValueError, AttributeError):
        values[CONF_SEED_TOTAL] = None


def _settings(tariff, existing):
    categories = list(tariff.water)
    diameters = list(tariff.base)
    return vol.Schema({
        vol.Required(CONF_CATEGORY, default=existing.get(CONF_CATEGORY, categories[0])): vol.In(categories),
        vol.Required(CONF_DIAMETER, default=existing.get(CONF_DIAMETER, diameters[0])): vol.In(diameters),
        vol.Required(CONF_BASE_OVERRIDE, default=existing.get(CONF_BASE_OVERRIDE, -1)): vol.All(vol.Coerce(float), vol.Range(min=-1, max=100000000)),
        vol.Required(CONF_SEWER, default=existing.get(CONF_SEWER, True)): bool,
        vol.Required(CONF_LEVY, default=existing.get(CONF_LEVY, -1)): vol.All(vol.Coerce(float), vol.Range(min=-1, max=100000)),
    })

def _valid_settings(user_input):
    return all(user_input[k] == -1 or user_input[k] >= 0
               for k in (CONF_BASE_OVERRIDE, CONF_LEVY))

class WaterBillConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 2

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            if error := _billing_error(self.hass, user_input, user_input[CONF_REGION]):
                errors["base"] = error
            else:
                self.initial = dict(user_input)
                if self.initial[CONF_MODE] == MODE_TOTAL:
                    _save_seed(self.hass, self.initial)
                await self.async_set_unique_id(f"{user_input[CONF_REGION]}:{user_input[CONF_SOURCE]}")
                self._abort_if_unique_id_configured()
                self.tariff = await self.hass.async_add_executor_job(load_bundle, user_input[CONF_REGION])
                return await self.async_step_rates()
        return self.async_show_form(step_id="user", data_schema=_billing_settings(user_input or {}).extend({
            vol.Required(CONF_REGION, default=(user_input or {}).get(CONF_REGION, "kr_gyeongbuk_gumi")):
                vol.In({k: p.name for k,p in PROVIDERS.items()}),
        }), errors=errors)

    async def async_step_rates(self, user_input=None):
        errors = {}
        if user_input is not None:
            if _valid_settings(user_input):
                return self.async_create_entry(
                    title=f"{PROVIDERS[self.initial[CONF_REGION]].name} 수도요금 ({self.initial[CONF_SOURCE]})",
                    data={**self.initial, **user_input, CONF_NEEDS_REVIEW: False})
            errors["base"] = "invalid_rate"
        return self.async_show_form(step_id="rates", data_schema=_settings(self.tariff, user_input or {}), errors=errors)

    @staticmethod
    def async_get_options_flow(config_entry):
        return WaterBillOptionsFlow()

class WaterBillOptionsFlow(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        existing = {**self.config_entry.data, **self.config_entry.options}
        tariff = await self.hass.async_add_executor_job(load_bundle, existing[CONF_REGION])
        errors = {}
        review = existing.get(CONF_NEEDS_REVIEW, False)
        if user_input is not None:
            if not _valid_settings(user_input):
                errors["base"] = "invalid_rate"
            elif error := _billing_error(self.hass, user_input, existing[CONF_REGION], self.config_entry.entry_id):
                errors["base"] = error
            elif review and not user_input.get(CONF_REVIEW_CONFIRMED):
                errors["base"] = "review_required"
            else:
                saved = dict(user_input)
                if saved[CONF_MODE] == MODE_TOTAL:
                    previous_identity = (existing.get(CONF_MODE, MODE_PERIOD), existing.get(CONF_SOURCE), existing.get(CONF_READING_DAY, 1))
                    new_identity = (saved[CONF_MODE], saved[CONF_SOURCE], saved[CONF_READING_DAY])
                    if previous_identity != new_identity:
                        _save_seed(self.hass, saved)
                    else:
                        saved[CONF_SEED_PERIOD] = existing.get(CONF_SEED_PERIOD)
                        saved[CONF_SEED_TOTAL] = existing.get(CONF_SEED_TOTAL)
                        saved[CONF_INITIAL_USAGE] = existing.get(CONF_INITIAL_USAGE, -1)
                saved.pop(CONF_REVIEW_CONFIRMED, None)
                saved[CONF_NEEDS_REVIEW] = False
                return self.async_create_entry(title="", data=saved)
        defaults = user_input or {**existing, CONF_INITIAL_USAGE: -1}
        schema = _settings(tariff, defaults).extend(_billing_settings(defaults).schema)
        if review:
            schema = schema.extend({
                vol.Required(CONF_REVIEW_CONFIRMED, default=False): bool,
            })
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)
