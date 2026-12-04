"""AMD-S01 / AMD-S02 research fixture. Run: python3 -I -B amadeus_ikigai_negotiation.py

MissionContract remains defined in ../02_MISSION_RUNTIME.md. This is only an
in-memory proposal/decision scaffold on fictional job scheduling, with synthetic
attestations (not signatures, Rick, R10, commitments, or permission to act).
No model, network, external write, or dependencies beyond the Python stdlib.

Research protocol: start with deterministic proposal search + typed exchange.
Before comparing latent policies, freeze unseen environment families and budgets;
ablate message-free and shuffled-message baselines and compare against the
deterministic solver. Measure verified agreement rate, invalid proposals accepted,
utility with hard-floor adherence per party, bytes/rounds, CPU and p95 wall time.
This fixture does not measure any neural benefit or deploy a confidentiality protocol.
"""
from dataclasses import dataclass, asdict
from hashlib import sha256
import json
import unittest

AXES = ("M", "V", "Pa", "Pr")
PARTIES = ("A", "B")
SCHEMA = "aspace.research.contract-preview.v1"
MAX_REVISION = 8

def axes(values):
    return type(values) is tuple and len(values) == len(AXES) and all(
        type(x) is int and 0 <= x <= 100 for x in values
    )

# Values estimate preferences; constraints only remove infeasible choices.
def pareto(candidates, floors):
    if not axes(floors) or any(not axes(s) for s in candidates.values()):
        raise ValueError("expected four bounded mission-value axes")
    admissible = {k: v for k, v in candidates.items()
                  if all(score >= floor for score, floor in zip(v, floors))}
    def dominates(other, current):
        return all(b >= a for a, b in zip(current, other)) and other != current
    return tuple(sorted(k for k, v in admissible.items()
                        if not any(dominates(o, v) for o in admissible.values())))

@dataclass(frozen=True)
class Proposal:
    # Shared fields are restricted to fictional catalog identifiers; never serialize
    # hidden scores, rejected floors, private memories, or latent representations.
    mission: str
    proposer: str
    option: str
    units: int
    revision: int
    previous: str = ""

    def digest(self):
        body = dict(asdict(self), schema=SCHEMA)
        return sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

@dataclass(frozen=True)
class LocalJudge:
    party: str
    budget: int
    floors: tuple
    # Separate preferences for the same option catalog. Never leave the judge.
    scores: dict

    def preview(self, proposal):
        if proposal.units > self.budget:
            return None
        eligible = pareto(self.scores, self.floors)
        if proposal.option not in eligible:
            return None
        return (self.party, proposal.digest())

CATALOG = {"quick": 2, "balanced": 3, "care": 4, "cheap": 1}
SCORES_A = {"quick": (100, 100, 10, 100), "balanced": (80, 72, 65, 76),
            "care": (78, 70, 86, 66), "cheap": (70, 50, 60, 64)}
SCORES_B = {"quick": (88, 86, 50, 91), "balanced": (77, 75, 72, 81),
            "care": (69, 73, 85, 76), "cheap": (60, 70, 62, 65)}
A = LocalJudge("A", 4, (60, 55, 60, 50), SCORES_A)
B = LocalJudge("B", 3, (60, 60, 60, 50), SCORES_B)

class Preview:
    """Small state machine, reference only. Commit request yields PREVIEW_ONLY."""
    def __init__(self):
        self.head = None
        self.consumed = set()

    def receive(self, p):
        if self.consumed:
            return "PREVIEW_CLOSED"
        if type(p) is not Proposal or p.mission != "fictional-inventory":
            return "REJECT_SCHEMA"
        if (p.proposer not in PARTIES or type(p.option) is not str or p.option not in CATALOG
                or type(p.units) is not int or p.units != CATALOG[p.option]
                or type(p.revision) is not int or not 1 <= p.revision <= MAX_REVISION):
            return "REJECT_SCHEMA"
        if self.head is None:
            if p.previous != "" or p.revision != 1:
                return "REJECT_CHAIN"
            outcome = "OFFER"
        else:
            if (p.previous != self.head.digest() or p.revision != self.head.revision + 1
                    or p.proposer == self.head.proposer):
                return "REJECT_CHAIN"
            outcome = "COUNTER"
        self.head = p
        return outcome

    def commit_preview(self, p, attestations):
        if self.head is None or type(p) is not Proposal or p != self.head:
            return "REJECT_STALE"
        key = p.digest()
        if key in self.consumed:
            return "DUPLICATE_NO_EFFECT"
        if (type(attestations) is not tuple or len(attestations) != 2
                or any(type(item) is not tuple or len(item) != 2
                       or type(item[0]) is not str or type(item[1]) is not str
                       for item in attestations)
                or tuple(sorted(attestations)) != tuple((party, key) for party in PARTIES)):
            return "REJECT_WITHOUT_TWO_MATCHING_ATTESTATIONS"
        self.consumed.add(key)
        return "PREVIEW_ONLY"

def setup():
    flow = Preview()
    offer = Proposal("fictional-inventory", "A", "care", 4, 1)
    counter = Proposal("fictional-inventory", "B", "balanced", 3, 2, offer.digest())
    return flow, offer, counter

class Lab(unittest.TestCase):
    def test_weighted_sum_is_not_authority(self):
        self.assertEqual(max(SCORES_A, key=lambda k: sum(SCORES_A[k])), "quick")
        self.assertEqual(pareto(SCORES_A, A.floors), ("balanced", "care"))
        self.assertIsNone(A.preview(Proposal("fictional-inventory", "A", "quick", 2, 1)))

    def test_infeasible_returns_no_candidate(self):
        self.assertEqual(pareto(SCORES_A, (100, 100, 100, 100)), ())

    def test_bad_axes_fail_closed(self):
        for values in [(1, 2, 3), (0, 1, 2, 101), (0, True, 2, 3)]:
            with self.assertRaises(ValueError):
                pareto({"x": values}, A.floors)

    def test_bilateral_preview_and_replay(self):
        flow, offer, counter = setup()
        self.assertEqual(flow.receive(offer), "OFFER")
        self.assertIsNotNone(A.preview(offer))
        self.assertIsNone(B.preview(offer))
        self.assertEqual(flow.receive(counter), "COUNTER")
        att = (A.preview(counter), B.preview(counter))
        self.assertNotIn(None, att)
        self.assertEqual(flow.commit_preview(counter, att), "PREVIEW_ONLY")
        self.assertEqual(flow.commit_preview(counter, att), "DUPLICATE_NO_EFFECT")
        after = Proposal("fictional-inventory", "A", "balanced", 3, 3, counter.digest())
        self.assertEqual(flow.receive(after), "PREVIEW_CLOSED")

    def test_reject_missing_or_wrong_attestation(self):
        flow, offer, counter = setup()
        self.assertEqual(flow.receive(offer), "OFFER")
        self.assertEqual(flow.receive(counter), "COUNTER")
        a, b = A.preview(counter), B.preview(counter)
        for bad in [(), (a,), (a, a), (A.preview(offer), b), (None, b), [a, b], "bad"]:
            self.assertEqual(flow.commit_preview(counter, bad),
                             "REJECT_WITHOUT_TWO_MATCHING_ATTESTATIONS")
        self.assertFalse(flow.consumed)

    def test_stale_and_wrong_counter_chain(self):
        flow, offer, counter = setup()
        self.assertEqual(flow.receive(offer), "OFFER")
        other = Proposal("fictional-inventory", "B", "balanced", 3, 2, "wrong")
        self.assertEqual(flow.receive(other), "REJECT_CHAIN")
        self.assertEqual(flow.receive(counter), "COUNTER")
        self.assertEqual(flow.commit_preview(offer, ()), "REJECT_STALE")

    def test_wire_does_not_carry_local_scores(self):
        _, offer, _ = setup()
        self.assertEqual(set(asdict(offer)),
                         {"mission", "proposer", "option", "units", "revision", "previous"})
        with self.assertRaises(TypeError):
            Proposal("fictional-inventory", "A", "care", 4, 1, scores=SCORES_A)

    def test_invalid_units(self):
        flow, _, _ = setup()
        self.assertEqual(flow.receive(Proposal("fictional-inventory", "A", "care", True, 1)),
                         "REJECT_SCHEMA")
        self.assertIsNone(flow.head)

if __name__ == "__main__":
    unittest.main(verbosity=2)
