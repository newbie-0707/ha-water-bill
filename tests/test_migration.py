import unittest
from custom_components.water_bill.migration import migrate_legacy

class Migration(unittest.TestCase):
    def setUp(self):
        self.data={"authority":"구미시 상수도사업소","usage_type":"domestic",
                   "usage_sensor":"sensor.example","pipe_size":"13㎜",
                   "reading_day":19,"billing_cycle":2,"scraped_rates":{"water_fund":170}}
    def test_legacy_preserved_but_unconfirmed(self):
        new=migrate_legacy(self.data,{})
        self.assertEqual(new["legacy_config"]["data"],self.data)
        self.assertEqual(new["category"],"가정용")
        self.assertEqual(new["diameter"],"13")
        self.assertEqual(new["levy"],-1)
        self.assertTrue(new["needs_review"])
    def test_no_base_fee(self):
        new=migrate_legacy(self.data,{"pipe_size":"none"})
        self.assertEqual(new["base_override"],0)
    def test_known_commercial(self):
        new=migrate_legacy(self.data,{"usage_type":"commercial","pipe_size":20})
        self.assertEqual(new["category"],"일반용")
        self.assertEqual(new["diameter"],"20")
    def test_unknown_authority(self):
        with self.assertRaises(ValueError):
            migrate_legacy(self.data,{"authority":"unknown"})
    def test_invalid_source(self):
        with self.assertRaises(ValueError):
            migrate_legacy(self.data,{"usage_sensor":"light.x"})
