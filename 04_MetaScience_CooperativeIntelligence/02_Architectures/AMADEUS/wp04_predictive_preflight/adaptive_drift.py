"""WP04: prequential drift detector with charged, propensity-logged sentinels.

A fresh bank of streams switches warning polarity and then recovers.
Policy sees only a warning, inspection quote and past purchased evidence,
not the regime or counterfactual outcomes. Every policy requires a positive
inspection certificate to choose primary. The detector tracks relative
Brier loss against the old prior; this is a monitoring heuristic, not an
estimated guarantee or a JEPA model.
"""
from __future__ import annotations

from collections import Counter, deque
from dataclasses import asdict, dataclass
from fractions import Fraction as F
import hashlib
import json
import random

REFERENCE = "e7a62c0e3bb16a3f9e5a532f7702ea804465c64b"
VERSION = "wp04-prequential-sentinels-v1"
STREAMS = 32
PHASE_LENGTH = 192
WINDOW = 64
THRESHOLD = F(1, 25)
RESERVE, PRIMARY = 8, 3
PRIOR = F(5, 12)
CANDIDATE = {"cool": F(2, 3), "warm": F(1, 6)}
PHASES = ("aligned", "inverted", "recovered")


@dataclass(frozen=True)
class Quote:
    signal: str
    inspection_fee: int
    inspection_fits: bool


@dataclass(frozen=True)
class Mission:
    quote: Quote
    healthy: bool
    certified_if_inspected: bool


def stream(key):
    """Judge-side inputs; no mission ID, phase or seed is passed to policy."""
    rng = random.Random(f"{VERSION}:world:{key}")
    for phase in PHASES:
        for _ in range(PHASE_LENGTH):
            healthy = rng.randrange(100) < 52
            reliable = rng.randrange(100) < (19 if phase == "inverted" else 81)
            if phase == "recovered":
                reliable = rng.randrange(100) < 72
            good_signal = healthy if reliable else not healthy
            fits = rng.randrange(100) >= 15
            fee = 1 if rng.randrange(100) < 63 else 2
            decisive = rng.randrange(100) >= 13
            yield phase, Mission(Quote("cool" if good_signal else "warm", fee, fits),
                                 healthy, healthy and decisive)


class Monitor:
    def __init__(self, mode):
        self.mode = mode
        self.window = deque()
        self.total = F(0)
        self.state = "uncertain"

    @property
    def rate(self):
        if self.mode == "fixed_sentinel":
            return F(1, 4)
        return {"uncertain": F(1, 2), "trusted": F(1, 8), "fallback": F(1, 4)}[self.state]

    def observe(self, quote, *, sentinel, rate, public_green):
        if not quote.inspection_fits:
            if sentinel:
                raise ValueError("ineligible inspection")
            return
        if sentinel:
            if type(public_green) is not bool or not 0 < rate <= 1:
                raise ValueError("missing or invalid paid evidence")
            history = CANDIDATE[quote.signal]
            delta = ((history - public_green)**2 - (PRIOR - public_green)**2) / rate
            row = (delta, 1)
        else:
            # Crucial: selective observations never enter the estimator.
            row = (F(0), 0)
        if len(self.window) == WINDOW:
            self.total -= self.window.popleft()[0]
        self.window.append(row)
        self.total += row[0]
        if len(self.window) < WINDOW or sum(n for _, n in self.window) < 6:
            self.state = "uncertain"
        elif self.total < -THRESHOLD * WINDOW:
            self.state = "trusted"
        elif self.total > THRESHOLD * WINDOW:
            self.state = "fallback"
        else:
            self.state = "uncertain"


def decide(quote, mode, monitor, coin):
    if not quote.inspection_fits:
        return False, False, F(0), False
    if monitor is not None:
        p = monitor.rate
        # coin is independent of the quote and judge; precision exact (8 slots)
        sentinel = coin < 8 * p
        probability = CANDIDATE[quote.signal] if monitor.state == "trusted" else PRIOR
    else:
        sentinel, p = False, F(0)
        probability = (CANDIDATE[quote.signal] if mode == "frozen_history" else
                       PRIOR if mode == "constant_prior" else 1 if mode == "always_inspect" else 0)
    economic = probability * (RESERVE - PRIMARY) > quote.inspection_fee
    return sentinel or economic, sentinel, p, economic


def evaluate(rows, mode, key):
    monitor = Monitor(mode) if mode in {"adaptive", "fixed_sentinel"} else None
    urn = random.Random(f"{VERSION}:sentinel:{key}")
    totals = {phase: Counter() for phase in PHASES}
    for phase, mission in rows:
        quote = mission.quote
        t = totals[phase]
        inspect, sentinel, propensity, economic = decide(quote, mode, monitor, urn.randrange(8))
        if monitor is not None:
            t[monitor.state] += 1
        # Independent judge emits a green certificate only after paid action.
        evidence = mission.certified_if_inspected if inspect else None
        primary = evidence is True
        verified = not primary or mission.healthy
        assert not (inspect and not quote.inspection_fits)
        t.update(missions=1, verified=int(verified), eligible=int(quote.inspection_fits),
                 cost=(quote.inspection_fee if inspect else 0) + (PRIMARY if primary else RESERVE),
                 inspections=int(inspect), sentinels=int(sentinel),
                 sentinel_spend=quote.inspection_fee if sentinel else 0,
                 added_exploration_cost=quote.inspection_fee if sentinel and not economic else 0)
        if monitor is not None:
            monitor.observe(quote, sentinel=sentinel, rate=propensity, public_green=evidence)
    return totals


def verify():
    # The exact design average for an eligible mission recovers the gap
    # at each sampling rate, independent of economics or signal class.
    for rate in (F(1, 2), F(1, 4), F(1, 8)):
        for quote in (Quote("cool", 1, True), Quote("warm", 2, True)):
            for green in (False, True):
                measures = []
                for coin in range(8):
                    m = Monitor("fixed_sentinel")
                    sentinel = coin < 8 * rate
                    m.observe(quote, sentinel=sentinel, rate=rate, public_green=green)
                    measures.append(m.total)
                target = (CANDIDATE[quote.signal] - green)**2 - (PRIOR - green)**2
                assert sum(measures) / 8 == target
    assert decide(Quote("cool", 1, False), "adaptive", Monitor("adaptive"), 0) == (False, False, 0, False)
    assert not decide(Quote("warm", 2, True), "frozen_history", None, 0)[0]
    aggregate, fingerprints = {}, {}
    rows = {key: tuple(stream(key)) for key in range(STREAMS)}
    for mode in ("reserve", "always_inspect", "constant_prior", "frozen_history",
                 "fixed_sentinel", "adaptive"):
        accum = {phase: Counter() for phase in PHASES}
        for key, missions in rows.items():
            for phase, values in evaluate(missions, mode, key).items():
                accum[phase].update(values)
        assert all(t["missions"] == t["verified"] == STREAMS * PHASE_LENGTH for t in accum.values())
        assert all(t["sentinels"] <= t["inspections"] <= t["eligible"] for t in accum.values())
        aggregate[mode] = accum
    for key, missions in rows.items():
        fingerprints[key] = [(phase, asdict(mission)) for phase, mission in missions]
    fingerprint = hashlib.sha256(json.dumps(fingerprints, sort_keys=True,
                                            separators=(",", ":")).encode()).hexdigest()
    return {"version": VERSION, "reference": REFERENCE, "stream_bank_sha256": fingerprint,
            "streams": STREAMS, "phase_length": PHASE_LENGTH, "window": WINDOW,
            "scope": "new synthetic streams; not an operational claim",
            "sentinel_rates": {"uncertain": "1/2", "trusted": "1/8", "fallback": "1/4"},
            "policies": aggregate}


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
