"""Exercise the integration's UI schema, manual meter, storage and sensors on real HA core."""
import asyncio
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from custom_components.water_bill.billing import period_bounds
from custom_components.water_bill.config_flow import _billing_settings, _billing_error
from custom_components.water_bill.coordinator import load_bundle
from custom_components.water_bill.meter import BillingMeter
from custom_components.water_bill.sensor import BillSensor

async def main():
    with TemporaryDirectory() as tmp:
        hass = HomeAssistant(tmp)
        await hass.config.async_set_time_zone("Asia/Seoul")
        hass.config_entries = SimpleNamespace(async_entries=lambda *a, **k: [])
        source = "sensor.example_lifetime"
        hass.states.async_set(source, "100", {"unit_of_measurement":"m³","state_class":"total_increasing"})
        settings = _billing_settings({})({"source":source,"billing_mode":"cumulative_meter","reading_day":19,"initial_usage":6.5})
        assert _billing_error(hass, settings, "kr_gyeongbuk_gumi") is None
        settings.update(region="kr_gyeongbuk_gumi", category="가정용", diameter="13", base_override=-1,
                        sewer=True, levy=-1, seed_total="100",
                        seed_period=period_bounds(dt_util.now(),19)[0].date().isoformat())
        entry=SimpleNamespace(entry_id="manual_meter_smoke")
        tracker=BillingMeter(hass,entry,settings)
        await tracker.async_start()
        assert tracker.valid and tracker.period.complete and tracker.period.volume == Decimal("6.5")
        rate=load_bundle("kr_gyeongbuk_gumi")
        coordinator=SimpleNamespace(meter=tracker,data=rate,status="bundled",last_success=None)
        usage=BillSensor(coordinator,entry.entry_id,settings,"billing_volume")
        bill=BillSensor(coordinator,entry.entry_id,settings,"total")
        usage.hass=bill.hass=hass
        assert usage.native_value == Decimal("6.5")
        assert bill.native_value == 8410
        hass.states.async_set(source,"101",{"unit_of_measurement":"m³"})
        await hass.async_block_till_done()
        assert usage.native_value == Decimal("7.5")
        await tracker.async_stop()
        assert Path(tmp,".storage","water_bill.billing.manual_meter_smoke").exists()
        restored=BillingMeter(hass,entry,settings)
        await restored.async_start()
        assert restored.period.volume == Decimal("7.5")
        hass.states.async_set(source,"unavailable",{"unit_of_measurement":"m³"})
        await hass.async_block_till_done()
        assert not restored.valid
        await restored.async_stop()
        await hass.async_stop(force=True)

if __name__ == "__main__":
    asyncio.run(main())
