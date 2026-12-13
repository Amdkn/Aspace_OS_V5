"""Blind online transfer of the frozen WP04 monitor to temporal-order signals.

Reuses the existing decision probabilities, thresholds, window and evidence
accounting without tuning on these streams. New quote sequences alternate
aligned, inverted and recovered regimes. Only the evaluator sees regime or
unpaid certificates. This is statistical, not learned JEPA.
"""
from collections import Counter
from hashlib import sha256
import json
import random

from adaptive_drift import Monitor, PHASES, PRIMARY, Quote, RESERVE, decide
from temporal_order_control import Quote as HistoryQuote, World, dispatch, temporal

VERSION = "wp04-temporal-drift-transfer-v1"
STREAMS = 16
N = 192
POLICIES = ("reserve", "constant_prior", "frozen_history", "fixed_sentinel", "adaptive")


def bank(key):
    rng = random.Random(f"{VERSION}:world:{key}")
    for phase in PHASES:
        aligned_probability = {"aligned": 7, "inverted": 1, "recovered": 7}[phase]
        for _ in range(N):
            size = rng.randrange(17, 23)
            cluster = bool(rng.randrange(2))
            first = rng.randrange(1, size - 3)
            second = first + 1 if cluster else rng.randrange(first + 2, size - 1)
            history = tuple(int(i in (first, second)) for i in range(size))
            fee, slots = rng.randint(1, 2), (2 if rng.randrange(5) else 1)
            healthy = cluster == (rng.randrange(8) < aligned_probability)
            yield phase, World(HistoryQuote(history, fee, slots), healthy, rng.randrange(5) != 0)


def evaluate(key, missions, mode, *, evidence_draws=None):
    monitor = Monitor(mode) if mode in {"adaptive", "fixed_sentinel"} else None
    rng = random.Random(f"{VERSION}:evidence:{key}")
    totals = {phase: Counter() for phase in PHASES}
    events = []
    if evidence_draws is None:
        evidence_draws = (rng.randrange(8) for _ in range(len(missions)))
    for (phase, case), draw in zip(missions, evidence_draws, strict=True):
        raw = case.quote
        quote = Quote("cool" if temporal(raw) else "warm", raw.fee, raw.slots == 2)
        state = monitor.state if monitor else None
        inspect, sentinel, rate, economic = decide(quote, mode, monitor, draw)
        cost, verified, receipt = dispatch(case, lambda _: inspect)
        if not verified or sentinel and not inspect:
            raise AssertionError("uncertified route or unpaid sentinel")
        green = receipt == "verified_primary" if inspect else None
        if cost != (raw.fee if inspect else 0) + (PRIMARY if green else RESERVE):
            raise AssertionError("incorrect inspection/route cost accounting")
        t = totals[phase]
        t.update(verified=1, cost=cost, eligible=int(quote.inspection_fits),
                 fees=raw.fee if inspect else 0, inspections=int(inspect),
                 sentinels=int(sentinel), exploration_fees=raw.fee if sentinel and not economic else 0)
        if monitor:
            t[state] += 1
            monitor.observe(quote, sentinel=sentinel, rate=rate, public_green=green)
        events.append((quote.signal, raw.fee, raw.slots, state, str(rate), inspect, sentinel, economic, receipt))
    return totals, events


def run():
    runs = {key: tuple(bank(key)) for key in range(STREAMS)}
    if any(len(rows) != 3 * N for rows in runs.values()):
        raise AssertionError("invalid stream")
    summaries, digests, individual = {}, {}, {}
    for mode in POLICIES:
        digest = sha256()
        acc = {phase: Counter() for phase in PHASES}
        individual[mode] = []
        for key, cases in runs.items():
            totals, events = evaluate(key, cases, mode)
            individual[mode].append({phase: values["cost"] for phase, values in totals.items()})
            digest.update(json.dumps(events, separators=(",", ":")).encode())
            for phase, values in totals.items():
                if values["verified"] != N or not values["sentinels"] <= values["inspections"] <= values["eligible"]:
                    raise AssertionError("unverified or ineligible decisions")
                acc[phase].update(values)
        summaries[mode], digests[mode] = acc, digest.hexdigest()
    adaptive = individual["adaptive"]
    deltas = {
        other: {phase: [a[phase] - b[phase] for a, b in zip(adaptive, individual[other], strict=True)]
                for phase in PHASES}
        for other in ("frozen_history", "constant_prior", "fixed_sentinel")
    }
    return {"schema": VERSION, "upstream_monitor": "928d455a3901a5d80d0692bb5424b1289b9c4f55",
            "upstream_order_control": "85a20f69308d448e630da6c241f5ec6ecf340df0",
            "streams": STREAMS, "missions_per_phase": N, "policies": summaries,
            "paired_stream_cost_delta_adaptive": deltas, "policy_trace_sha256": digests}


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))
