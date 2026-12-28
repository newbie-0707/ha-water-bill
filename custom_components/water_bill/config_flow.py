"""UI setup and editable options. No HA config-file edits."""
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers.selector import EntitySelector, EntitySelectorConfig
from .const import (DOMAIN, CONF_REGION, CONF_SOURCE, CONF_CATEGORY, CONF_DIAMETER,
                    CONF_BASE_OVERRIDE, CONF_SEWER, CONF_LEVY, CONF_NEEDS_REVIEW, CONF_REVIEW_CONFIRMED)
from .coordinator import load_bundle
from .providers import PROVIDERS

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
        if user_input is not None:
            self.initial = user_input
            await self.async_set_unique_id(f"{user_input[CONF_REGION]}:{user_input[CONF_SOURCE]}")
            self._abort_if_unique_id_configured()
            self.tariff = await self.hass.async_add_executor_job(load_bundle, user_input[CONF_REGION])
            return await self.async_step_rates()
        return self.async_show_form(step_id="user", data_schema=vol.Schema({
            vol.Required(CONF_REGION, default="kr_gyeongbuk_gumi"): vol.In({k: p.name for k,p in PROVIDERS.items()}),
            vol.Required(CONF_SOURCE): EntitySelector(EntitySelectorConfig(domain="sensor")),
        }))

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
            elif review and not user_input.get(CONF_REVIEW_CONFIRMED):
                errors["base"] = "review_required"
            else:
                saved = dict(user_input)
                if CONF_SOURCE in existing and CONF_SOURCE not in saved and CONF_SOURCE in self.config_entry.options:
                    saved[CONF_SOURCE] = existing[CONF_SOURCE]
                saved.pop(CONF_REVIEW_CONFIRMED, None)
                saved[CONF_NEEDS_REVIEW] = False
                return self.async_create_entry(title="", data=saved)
        schema = _settings(tariff, user_input or existing)
        if review:
            schema = schema.extend({
                vol.Required(CONF_SOURCE, default=(user_input or existing)[CONF_SOURCE]): EntitySelector(EntitySelectorConfig(domain="sensor")),
                vol.Required(CONF_REVIEW_CONFIRMED, default=False): bool,
            })
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)
