from datetime import datetime, date
from decimal import Decimal as D
from zoneinfo import ZoneInfo
import unittest

from custom_components.water_bill.billing import period_bounds, observe, MeterPeriod

KST = ZoneInfo("Asia/Seoul")
def t(year, month, day, h=0, m=0):
    return datetime(year, month, day, h, m, tzinfo=KST)

class Billing(unittest.TestCase):
    def test_19th_cycle(self):
        self.assertEqual(period_bounds(t(2026,12,18,23,59),19),(t(2026,11,19),t(2026,12,19)))
        self.assertEqual(period_bounds(t(2026,12,19),19),(t(2026,12,19),t(2027,1,19)))
    def test_31st_clamp_and_leap(self):
        self.assertEqual(period_bounds(t(2027,2,28),31),(t(2027,2,28),t(2027,3,31)))
        self.assertEqual(period_bounds(t(2028,2,29),31),(t(2028,2,29),t(2028,3,31)))
        self.assertEqual(period_bounds(t(2028,4,30),31),(t(2028,4,30),t(2028,5,31)))
    def test_initial_unknown_partial(self):
        p=observe(None,t(2026,12,28,21),19,D("100"))
        self.assertFalse(p.complete)
        self.assertEqual(p.volume,0)
        p=observe(p,t(2026,12,29),19,D("100.75"))
        self.assertEqual(p.volume,D("0.75"))
    def test_seed_complete(self):
        p=observe(None,t(2026,12,28,21),19,D("100"),D("6.5"))
        self.assertTrue(p.complete)
        p=observe(p,t(2026,12,29),19,D("101"))
        self.assertEqual(p.volume,D("7.5"))
    def test_invalid_seed(self):
        with self.assertRaises(ValueError):
            observe(None,t(2026,12,28,21),19,D("5"),D("6.5"))
    def test_boundary_complete_old_and_reset(self):
        p=observe(None,t(2026,12,28),19,D("100"),D("6.5"))
        p=observe(p,t(2027,1,19),19,D("105"),live_boundary=True)
        self.assertEqual(p.previous,D("11.5"))
        self.assertEqual(p.volume,0)
        self.assertTrue(p.complete)
        p=observe(p,t(2027,1,20),19,D("107"))
        self.assertEqual(p.volume,D("2"))
        self.assertEqual(p.previous,D("11.5"))
    def test_first_partial_becomes_complete_next_boundary(self):
        p=observe(None,t(2026,12,28),19,D("100"))
        p=observe(p,t(2027,1,19),19,D("105"),live_boundary=True)
        self.assertIsNone(p.previous)
        self.assertTrue(p.complete)
    def test_restart_in_same_period(self):
        p=observe(None,t(2026,12,28),19,D("100"),D("6.5"))
        restored=MeterPeriod.load(p.dump())
        self.assertEqual(restored,p)
        self.assertEqual(observe(restored,t(2026,12,29),19,D("102")).volume,D("8.5"))
    def test_restart_across_boundary_partial(self):
        p=observe(None,t(2026,12,28),19,D("100"),D("6.5"))
        p=observe(p,t(2027,1,20),19,D("105"))
        self.assertFalse(p.complete)
        self.assertEqual(p.volume,0)
        self.assertIsNone(p.previous)
    def test_skipped_month_never_claim_complete(self):
        p=observe(None,t(2026,12,28),19,D("100"),D("6.5"))
        p=observe(p,t(2027,2,19),19,D("115"),live_boundary=True)
        self.assertFalse(p.complete)
        self.assertIsNone(p.previous)
    def test_late_boundary_never_claim_complete(self):
        p=observe(None,t(2026,12,28),19,D("100"),D("6.5"))
        p=observe(p,t(2027,1,19,0,2),19,D("105"),live_boundary=True)
        self.assertFalse(p.complete)
        self.assertIsNone(p.previous)
    def test_drop_does_not_add_phantom_lifetime_reading(self):
        p=observe(None,t(2026,12,28),19,D("100"),D("6.5"))
        p=observe(p,t(2026,12,29),19,D("0"))
        self.assertEqual(p.last_total,D("100"))
        self.assertFalse(p.complete)
        p=observe(p,t(2026,12,30),19,D("101"))
        self.assertEqual(p.volume,D("7.5"))
        self.assertFalse(p.complete)
    def test_clock_rollback(self):
        p=observe(None,t(2026,12,28),19,D("100"))
        with self.assertRaises(ValueError):
            observe(p,t(2026,11,28),19,D("101"))
    def test_corrupt_state(self):
        with self.assertRaises(ValueError):
            MeterPeriod.load({"start":"2026-12-19","last_total":"NaN","volume":"1","complete":True,"previous":None})
if __name__ == "__main__":
    unittest.main()
