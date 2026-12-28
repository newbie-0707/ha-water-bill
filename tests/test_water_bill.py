from datetime import date
from pathlib import Path
from decimal import Decimal
from dataclasses import replace
import json
import unittest

from custom_components.water_bill.model import (
    Tariff, Tier, calculate, usage_m3, progressive, ensure_safe_update
)
from custom_components.water_bill.providers import PROVIDERS

ROOT = Path(__file__).resolve().parent.parent
PROVIDER = PROVIDERS["kr_gyeongbuk_gumi"]
HTML = (ROOT / "tests/gumi_tables.html").read_text(encoding="utf-8")
LEVY_HTML = (ROOT / "tests/gumi_levy.html").read_text(encoding="utf-8")
TODAY = date(2026,12,28)
BUNDLE = json.loads((ROOT / "custom_components/water_bill/tariffs/kr_gyeongbuk_gumi.json").read_text())

class TestTariff(unittest.TestCase):
    def setUp(self):
        self.tariff = PROVIDER.parse(HTML,TODAY)

    def test_official_fixture_and_bundle(self):
        self.assertEqual(replace(self.tariff,levy_rate=PROVIDER.parse_levy(LEVY_HTML),levy_source=PROVIDER.levy_source).to_dict(), BUNDLE)
        self.assertEqual(Tariff.from_dict(BUNDLE).levy_rate, 170)
        self.assertEqual(self.tariff.effective, {"water":"2021-11-01","sewer":"2020-11-01","base":"2021-11-01"})
        self.assertEqual(self.tariff.base["13"],1520)

    def test_progressive_boundaries(self):
        for volume, water, sewer in [("0",0,0),("20",10200,7600),("20.1",10271,7648),
                                     ("21",10910,8080),("30",17300,12400),("31",18490,13460)]:
            with self.subTest(volume=volume):
                self.assertEqual(progressive(Decimal(volume),self.tariff.water["가정용"]),water)
                self.assertEqual(progressive(Decimal(volume),self.tariff.sewer["가정용"]),sewer)

    def test_example_unknown_levy(self):
        bill=calculate(self.tariff,Decimal("6.5"),"가정용","13")
        self.assertEqual(bill,{"water":3315,"sewer":2470,"base":1520,"levy":None,"subtotal":7305,"total":None})

    def test_explicit_zero_levy_and_override(self):
        bill=calculate(self.tariff,Decimal("6.5"),"가정용","13",base_override=Decimal(0),sewer_enabled=False,levy_rate=Decimal(0))
        self.assertEqual(bill["total"],3315)
        self.assertEqual(bill["base"],0)
        self.assertEqual(bill["sewer"],0)

    def test_official_levy(self):
        self.assertEqual(PROVIDER.parse_levy(LEVY_HTML), 170)
        bill=calculate(Tariff.from_dict(BUNDLE),Decimal("6.5"),"가정용","13",levy_rate=Decimal(170))
        self.assertEqual(bill["total"],8410)
    def test_levy_missing_or_ambiguous(self):
        for doc in ("<html></html>", LEVY_HTML+LEVY_HTML):
            with self.assertRaises(ValueError):
                PROVIDER.parse_levy(doc)
    def test_undated_levy_change_rejected(self):
        bundle=Tariff.from_dict(BUNDLE)
        with self.assertRaises(ValueError):
            ensure_safe_update(bundle,replace(bundle,levy_rate=180),TODAY)
    def test_manual_levy_example_not_actual_rate(self):
        bill=calculate(self.tariff,Decimal("6.5"),"가정용","13",levy_rate=Decimal(100))
        self.assertEqual(bill["levy"],650)
        self.assertEqual(bill["total"],7955)

    def test_conversion(self):
        self.assertEqual(usage_m3("6500","L"),Decimal("6.5"))
        for value in ("unknown","unavailable","NaN","Infinity","-1"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                usage_m3(value,"m³")
        with self.assertRaises(ValueError):
            usage_m3(6,"kWh")

    def test_no_table(self):
        with self.assertRaises(ValueError):
            PROVIDER.parse("<html>Error</html>",TODAY)

    def test_missing_numeric_cell(self):
        with self.assertRaises(ValueError):
            PROVIDER.parse(HTML.replace(">510<",">-<",1),TODAY)

    def test_missing_tier_boundary(self):
        with self.assertRaises(ValueError):
            PROVIDER.parse(HTML.replace("21 ~ 30㎥","22 ~ 30㎥",1),TODAY)

    def test_future_effective_ignored(self):
        future=HTML.replace("2021.11월","2028.11월")
        t=PROVIDER.parse(future,TODAY)
        self.assertEqual(t.effective["water"],"2020-11-01")
        with self.assertRaises(ValueError):
            ensure_safe_update(self.tariff,t,TODAY)

    def test_same_date_changes_rejected(self):
        modified=PROVIDER.parse(HTML.replace(">510<",">520<",1),TODAY)
        with self.assertRaises(ValueError):
            ensure_safe_update(self.tariff,modified,TODAY)

    def test_new_date_changes_accepted(self):
        modified=PROVIDER.parse(HTML.replace(">510<",">520<",1).replace("2021.11월","2026.11월"),TODAY)
        ensure_safe_update(self.tariff,modified,TODAY)
        self.assertEqual(modified.water["가정용"][0].rate,520)

    def test_same_unchanged_rate_accepted(self):
        ensure_safe_update(self.tariff,PROVIDER.parse(HTML,TODAY),TODAY)

    def test_bad_source_rejected(self):
        with self.assertRaises(ValueError):
            ensure_safe_update(self.tariff,replace(self.tariff,source="https://other.invalid"),TODAY)

    def test_bad_final_tier_rejected(self):
        invalid=replace(self.tariff,water={**self.tariff.water,"가정용":(Tier(20,510),)})
        with self.assertRaises(ValueError):
            invalid.validate()

if __name__ == "__main__":
    unittest.main()
