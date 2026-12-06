"""Offline first slice for the AMADEUS weekly allocation. No dispatch or training.

The upstream observer supplies candidates and rank; this module does not infer
human priorities or estimate work from missing observations. Costs are integer
minutes of authorized execution capacity, not money or predicted human attention.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path

DOMAINS = tuple(f"LD{i:02d}" for i in range(1, 9))
OPERATING_SYSTEMS = ("Tech", "Life", "Areas/Business")


def _integer(value, field, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError(f"{field} must be an integer >= {minimum}")
    return value


def _date(value):
    if not isinstance(value, str):
        raise ValueError("expected an ISO calendar date")
    date = dt.date.fromisoformat(value)
    if date.isoformat() != value:
        raise ValueError("expected an ISO calendar date")
    return date


def allocate_week(document):
    observed_on = _date(document["as_of"])
    budget = _integer(document["capacity_minutes"], "capacity_minutes")
    freshness = _integer(document["freshness_days"], "freshness_days")
    pending = {
        d: {"domain": d, "state": "seek_evidence", "allocated_minutes": 0,
            "next_action": "collect_current_domain_evidence"}
        for d in DOMAINS
    }
    candidates, ids, nominated = [], set(), set()
    for item in document["candidates"]:
        d, os_name = item["domain"], item["os"]
        if d not in DOMAINS or os_name not in OPERATING_SYSTEMS:
            raise ValueError("unknown domain or OS")
        cid = item["candidate_id"]
        evidence = item["evidence_ref"]
        if any(not isinstance(item[key], str) or not item[key].strip()
               for key in ("owner_ref", "action")):
            raise ValueError("expected existing owner reference and action")
        if (not isinstance(cid, str) or not cid.strip() or cid in ids
                or not isinstance(evidence, str) or not evidence.strip()):
            raise ValueError("expected unique candidate id and evidence reference")
        ids.add(cid)
        _integer(item["rank"], "rank", 1)
        _integer(item["minutes"], "minutes", 1)
        date = _date(item["observed_on"])
        if date > observed_on:
            raise ValueError("future evidence is not admissible")
        if (observed_on - date).days > freshness:
            continue
        nominated.add(d)
        candidates.append(item)

    remaining = budget
    seen_domains = set()
    for item in sorted(candidates, key=lambda x: (x["rank"], x["minutes"], x["candidate_id"])):
        d, cost = item["domain"], item["minutes"]
        if d in seen_domains or cost > remaining:
            continue
        remaining -= cost
        seen_domains.add(d)
        pending[d] = {field: item[field] for field in
                      ("domain", "os", "candidate_id", "evidence_ref", "observed_on",
                       "owner_ref", "action")}
        pending[d].update(state="allocated", allocated_minutes=cost)

    for d in nominated - seen_domains:
        pending[d].update(state="not_allocated_capacity", next_action="seek_smaller_candidate")

    return {"schema": "amadeus.weekly_allocation.v1", "mode": "observation_only",
            "as_of": document["as_of"], "capacity_minutes": budget,
            "unused_minutes": remaining, "domains": list(pending.values()),
            "by_os": {name: sum(r["allocated_minutes"] for r in pending.values()
                                if r.get("os") == name) for name in OPERATING_SYSTEMS}}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("input", type=Path, help="projected candidates without raw personal data")
    args = parser.parse_args(argv)
    print(json.dumps(allocate_week(json.loads(args.input.read_text("utf-8"))),
                     sort_keys=True, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
