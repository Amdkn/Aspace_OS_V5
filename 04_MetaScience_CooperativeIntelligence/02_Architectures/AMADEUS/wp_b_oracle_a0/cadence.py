#!/usr/bin/env python3
"""AMADEUS WP-B -- cadence of the Oracle A0 sessions inside a 12 Week Year.

Rules (owner decision, 2026-12-07):
  * Sprint sessions ("Million Dollar Weekend" sprints of 100M Offers) alternate
    by week, anchored on the 12WY Curie cycle start (Monday 2026-10-12):
      - week A (even week index): Monday, Wednesday, Friday;
      - week B (odd week index):  Tuesday, Thursday, Saturday.
  * Sunday is the Rock day of the 12WY: weekly review, no sprint session.
  * Every day, Pike (vision, the Admiral) receives and relays the Captains'
    states to Una (planning) with the delegation rule to the Holons:
    20 % Tech OS, 30 % Life OS, 50 % Areas OS.

A session's answers go into the Oracle form with the session DATE in the
"Semaine" field: import_oracle.py keys records by ISO date, so several
sessions per week are distinct records.

Stdlib only, deterministic.  CLI:
  python3 cadence.py                    # plan for today in America/New_York
  python3 cadence.py --date 2026-12-08  # plan for a given date
  python3 cadence.py --weeks 2          # next 14 days from --date/today
"""
import argparse
import datetime as dt
import json
import math
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

CALENDAR_ZONE = "America/New_York"
CYCLE_START = dt.date(2026, 10, 12)  # 12WY Curie, S01 Monday
CYCLE_WEEKS = 12
WEEK_A_DAYS = (0, 2, 4)  # Mon, Wed, Fri
WEEK_B_DAYS = (1, 3, 5)  # Tue, Thu, Sat
ROCK_DAY = 6             # Sunday
DELEGATION = {"tech_os": 0.20, "life_os": 0.30, "areas_os": 0.50}
DAY_NAMES = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")


def week_index(day):
    """0-based week number since CYCLE_START (negative before it)."""
    return (day - CYCLE_START).days // 7


def week_parity(day):
    return "A" if week_index(day) % 2 == 0 else "B"


def cycle_position(day):
    """(cycle number from 1, week in cycle S01..S12, or 'S13' buffer week)."""
    idx = week_index(day)
    cycle, rem = divmod(idx, CYCLE_WEEKS + 1)
    label = f"S{rem + 1:02d}" if rem < CYCLE_WEEKS else "S13"
    return cycle + 1, label


def is_sprint_day(day):
    days = WEEK_A_DAYS if week_parity(day) == "A" else WEEK_B_DAYS
    return day.weekday() in days


def day_plan(day):
    cycle, week = cycle_position(day)
    roles = ["pike_relay"]
    if day.weekday() == ROCK_DAY:
        roles.append("rock_12wy")
    elif is_sprint_day(day):
        roles.append("oracle_sprint")
    return {
        "date": day.isoformat(),
        "weekday": DAY_NAMES[day.weekday()],
        "cycle": cycle,
        "week": week,
        "parity": week_parity(day),
        "roles": roles,
        "delegation_target": DELEGATION,
    }


def delegation_gap(tech_os, life_os, areas_os):
    """Deviation of an allocation (any unit: hours, tasks) from 20/30/50.

    Returns shares and signed gaps in percentage points for a finite,
    non-negative allocation with a positive finite total.
    """
    values = (tech_os, life_os, areas_os)
    try:
        valid = all(type(value) in (int, float) and value >= 0 and math.isfinite(value)
                    for value in values)
        total = sum(values) if valid else 0
        finite_total = math.isfinite(total)
    except OverflowError:
        raise ValueError("allocation must be finite") from None
    if not valid:
        raise ValueError("allocation entries must be finite non-negative numbers")
    if total <= 0 or not finite_total:
        raise ValueError("allocation total must be positive and finite")
    shares = {"tech_os": tech_os / total, "life_os": life_os / total, "areas_os": areas_os / total}
    gaps = {k: round((shares[k] - DELEGATION[k]) * 100, 1) for k in DELEGATION}
    return {"shares": {k: round(v, 4) for k, v in shares.items()}, "gap_points": gaps,
            "max_abs_gap": max(abs(g) for g in gaps.values())}


def calendar_day(now=None):
    """Civil date in the Oracle calendar, not the machine's UTC date."""
    instante = dt.datetime.now(dt.timezone.utc) if now is None else now
    if instante.utcoffset() is None:
        raise ValueError("calendar timestamps must include a time zone")
    return instante.astimezone(ZoneInfo(CALENDAR_ZONE)).date()


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--date", help="YYYY-MM-DD (default: today in America/New_York)")
    ap.add_argument("--weeks", type=int, default=0, help="also list the next N weeks")
    args = ap.parse_args()
    try:
        start = dt.date.fromisoformat(args.date) if args.date is not None else calendar_day()
    except ZoneInfoNotFoundError:
        ap.error("America/New_York time zone data not found; pass --date YYYY-MM-DD")
    except ValueError as exc:
        ap.error(str(exc))
    days = 7 * args.weeks if args.weeks > 0 else 1
    for i in range(days):
        print(json.dumps(day_plan(start + dt.timedelta(days=i)), ensure_ascii=False))


if __name__ == "__main__":
    main()
