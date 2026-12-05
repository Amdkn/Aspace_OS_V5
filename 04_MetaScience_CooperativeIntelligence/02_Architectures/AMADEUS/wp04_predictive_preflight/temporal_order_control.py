"""WP04 control: does chronological order matter before buying evidence?

Matched histories have identical ends, lengths, symbol counts and inspection
quotes. Judge-only regime switches the association between a temporal
pattern and a useful certificate. No neural or real-world inference.
"""
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from hashlib import sha256
import json
import random

PHASES = {"fit": (0, 400, 8, 11), "stable": (400, 592, 12, 16),
          "inverted": (592, 784, 12, 16)}
RESERVE, PRIMARY = 8, 3
VERSION = "wp04-matched-temporal-order-v1"


@dataclass(frozen=True)
class Quote:
    history: tuple[int, ...]
    fee: int
    slots: int


@dataclass(frozen=True)
class World:
    quote: Quote
    healthy: bool
    cert_available: bool


def histogram(q):
    h = q.history
    return len(h), h[0], h[-1], sum(h), q.fee, q.slots


def temporal(q):
    return any(a == b == 1 for a, b in zip(q.history, q.history[1:]))


def cases(split):
    lo, hi, min_len, max_len = PHASES[split]
    for group in range(lo, hi):
        rng = random.Random(f"{VERSION}:{group}")
        n = rng.randint(min_len, max_len)
        at = rng.randrange(1, n - 3)
        adjacent = {at, at + 1}
        a = rng.randrange(1, n - 3)
        separated = {a, rng.randrange(a + 2, n - 1)}
        fee, slots = rng.randint(1, 2), 2 if rng.randrange(5) else 1
        cert_available = rng.randrange(5) != 0
        aligned = rng.randrange(8) != 0
        if split == "inverted":
            aligned = not aligned
        pair = tuple(
            World(Quote(tuple(int(i in sites) for i in range(n)), fee, slots),
                  clustered == aligned, cert_available)
            for clustered, sites in ((True, adjacent), (False, separated))
        )
        if rng.randrange(2):
            pair = pair[::-1]
        yield pair


def fit(pairs, key):
    green, count = Counter(), Counter()
    for pair in pairs:
        for w in pair:
            if w.quote.slots == 2:
                v = key(w.quote)
                green[v] += int(w.healthy and w.cert_available)
                count[v] += 1
    return {k: Fraction(green[k] + 1, count[k] + 2) for k in count}


def dispatch(world, choose_inspect):
    q = world.quote
    if not choose_inspect(q):
        return (RESERVE, True, "reserve")
    if q.slots < 2:
        raise AssertionError("inspection missed the decision deadline")
    green = world.healthy and world.cert_available
    return (q.fee + (PRIMARY if green else RESERVE), not green or world.healthy,
            "verified_primary" if green else "inspected_reserve")


def report():
    fitted = list(cases("fit"))
    pooled = fit(fitted, lambda _: None)[None]
    history = fit(fitted, temporal)

    def rule(q, p):
        return q.slots == 2 and p * (RESERVE - PRIMARY) > q.fee

    policies = {
        "reserve": lambda q: False,
        "pooled_history_histogram": lambda q: rule(q, pooled),
        "temporal": lambda q: rule(q, history[temporal(q)]),
    }
    split_results, features = {}, {}
    for split in PHASES:
        pairs = list(cases(split))
        if len(pairs) != PHASES[split][1] - PHASES[split][0]:
            raise AssertionError("wrong paired population")
        features[split] = {w.quote.history for pair in pairs for w in pair}
        for a, b in pairs:
            if (histogram(a.quote) != histogram(b.quote) or
                    temporal(a.quote) == temporal(b.quote) or a.healthy == b.healthy):
                raise AssertionError("invalid matched pair")
            if policies["pooled_history_histogram"](a.quote) != policies["pooled_history_histogram"](b.quote):
                raise AssertionError("matched order-agnostic actions differ")
        if split == "fit":
            continue
        result = {}
        for name, policy in policies.items():
            results = [dispatch(w, policy) for pair in pairs for w in pair]
            if any(not verified for _, verified, _ in results):
                raise AssertionError("false completion")
            result[name] = {
                "verified": len(results), "total_cost": sum(c for c, _, _ in results),
                "inspections": sum(a != "reserve" for _, _, a in results),
                "trace_sha256": sha256(json.dumps(results).encode()).hexdigest(),
            }
        split_results[split] = result
    if features["fit"] & (features["stable"] | features["inverted"]):
        raise AssertionError("train/test telemetry overlap")
    return {"schema": VERSION, "test_cases_per_regime": 384, "fit_pairs": len(fitted),
            "train_test_exact_history_overlap": 0,
            "fitted_green_probability": {"pooled": str(pooled),
                                         "adjacent": str(history[True]),
                                         "separated": str(history[False])},
            "regimes": split_results}


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, sort_keys=True))
