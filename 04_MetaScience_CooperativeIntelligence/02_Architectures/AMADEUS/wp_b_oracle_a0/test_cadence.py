"""WP-B cadence tests (unittest, offline)."""
import datetime as dt
import contextlib
import io
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfoNotFoundError

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cadence as C  # noqa: E402

D = dt.date.fromisoformat


class CadenceTest(unittest.TestCase):
    def test_week_a_starts_monday_2026_12_07(self):
        # S09 of the Curie cycle, even week index -> A: Mon/Wed/Fri.
        self.assertEqual(C.cycle_position(D("2026-12-07")), (1, "S09"))
        self.assertEqual(C.week_parity(D("2026-12-07")), "A")
        sprint = [d for d in range(7) if C.is_sprint_day(D("2026-12-07") + dt.timedelta(days=d))]
        self.assertEqual(sprint, [0, 2, 4])

    def test_week_b_is_tue_thu_sat(self):
        start = D("2026-12-14")
        self.assertEqual(C.week_parity(start), "B")
        sprint = [d for d in range(7) if C.is_sprint_day(start + dt.timedelta(days=d))]
        self.assertEqual(sprint, [1, 3, 5])

    def test_three_sessions_per_week_and_sunday_is_rock(self):
        for monday in (D("2026-12-07"), D("2026-12-14"), D("2026-12-21")):
            plans = [C.day_plan(monday + dt.timedelta(days=i)) for i in range(7)]
            self.assertEqual(sum("oracle_sprint" in p["roles"] for p in plans), 3)
            self.assertEqual(plans[6]["roles"], ["pike_relay", "rock_12wy"])

    def test_pike_relay_every_day(self):
        for i in range(28):
            self.assertIn("pike_relay", C.day_plan(D("2026-12-07") + dt.timedelta(days=i))["roles"])

    def test_cycle_bounds(self):
        self.assertEqual(C.cycle_position(D("2026-10-12")), (1, "S01"))
        self.assertEqual(C.cycle_position(D("2027-01-03")), (1, "S12"))
        self.assertEqual(C.cycle_position(D("2027-01-04")), (1, "S13"))
        self.assertEqual(C.cycle_position(D("2027-01-11")), (2, "S01"))

    def test_delegation_gap(self):
        ok = C.delegation_gap(2, 3, 5)
        self.assertEqual(ok["max_abs_gap"], 0.0)
        off = C.delegation_gap(5, 3, 2)
        self.assertEqual(off["gap_points"], {"tech_os": 30.0, "life_os": 0.0, "areas_os": -30.0})
        with self.assertRaises(ValueError):
            C.delegation_gap(0, 0, 0)



    def test_rejects_invalid_allocation(self):
        for values in ((-1, 3, 8), (float("nan"), 3, 5), (float("inf"), 3, 5),
                       (True, 3, 5), ("2", 3, 5), (1e308, 1e308, 0), (10**1000, 3, 5)):
            with self.subTest(kind=type(values[0]).__name__):
                with self.assertRaises(ValueError):
                    C.delegation_gap(*values)
        self.assertEqual(C.delegation_gap(0, 3, 7)["shares"]["tech_os"], 0)



    def test_oracle_date_uses_calendar_zone(self):
        for value, expected, sprint in (
            ("2026-12-08T00:30:00+00:00", "2026-12-07", True),
            ("2026-12-20T00:30:00+00:00", "2026-12-19", True),
            ("2026-12-13T22:00:00+00:00", "2026-12-13", False),
            ("2027-07-02T00:15:00+00:00", "2027-07-01", None),
        ):
            with self.subTest(value=value):
                day = C.calendar_day(dt.datetime.fromisoformat(value))
                self.assertEqual(day, D(expected))
                if sprint is not None:
                    self.assertEqual(C.is_sprint_day(day), sprint)

    def test_cli_requires_explicit_date_without_zone_data(self):
        with patch.object(C, "ZoneInfo", side_effect=ZoneInfoNotFoundError), \
                patch.object(sys, "argv", ["cadence.py", "--date", "2026-12-07"]):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                C.main()
            self.assertIn("oracle_sprint", json.loads(out.getvalue())["roles"])
        with patch.object(C, "ZoneInfo", side_effect=ZoneInfoNotFoundError), \
                patch.object(sys, "argv", ["cadence.py"]):
            err = io.StringIO()
            with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as cm:
                C.main()
            self.assertEqual(cm.exception.code, 2)
            self.assertIn("pass --date YYYY-MM-DD", err.getvalue())


if __name__ == "__main__":
    unittest.main()
