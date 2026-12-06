"""WP01: does sparse probing repay its cost after a temporary drift?"""
from collections import Counter, deque
import json
from random import Random

from causal_history_control import episode
from conflict_drift_brake import DriftBrake, WINDOW
from learned_history_baseline import ACTIONS, TRAIN, fit, samples

PROBE_STRIDE = 8
RECOVERY_WINDOW = 8
MAX_RECOVERY_CONFLICTS = 2
STREAMS = 12
PAIRS_PER_PHASE = 160
SCENARIOS = {"stable": (8, 8, 8), "persistent_inversion": (8, 2, 2),
             "temporary_inversion": (8, 2, 8)}


class RestartableBrake(DriftBrake):
    def __init__(self, fixed, history):
        super().__init__(fixed, history)
        if fixed != "reassign":
            raise ValueError("this probe schedule requires a non-repair fallback")
        self.probe_receipts = deque(maxlen=RECOVERY_WINDOW)
        self.eligible = 0
        self.trips = []
        self.rearms = []

    def choose(self, trace):
        action = self.history[trace[0]]
        if self.tripped_at is None or action == self.fixed:
            return action
        self.eligible += 1
        return action if self.eligible % PROBE_STRIDE == 0 else self.fixed

    def observe(self, action, conflicts, index):
        if self.tripped_at is None:
            super().observe(action, conflicts, index)
            if self.tripped_at is not None:
                self.trips.append(index)
                self.eligible = 0
                self.probe_receipts.clear()
        elif action == "repair":
            self.probe_receipts.append(int(conflicts > 0))
            if (len(self.probe_receipts) == RECOVERY_WINDOW and
                    sum(self.probe_receipts) <= MAX_RECOVERY_CONFLICTS):
                self.rearms.append(index)
                self.tripped_at = None
                self.repair_receipts.clear()


def one_stream(schedule, stream, fixed, frozen):
    permanent = DriftBrake(fixed, frozen)
    probing = RestartableBrake(fixed, frozen)
    phases = []
    for phase, reliability in enumerate(schedule):
        first_seed = 10000 + (stream * len(schedule) + phase) * PAIRS_PER_PHASE
        rows = list(samples(range(first_seed, first_seed + PAIRS_PER_PHASE),
                            reliability, f"rearm-test-{stream}-{phase}"))
        Random(f"rearm-order-{stream}-{phase}").shuffle(rows)
        scores = {name: Counter(cost=0, conflicts=0, committed=0, probes=0)
                  for name in ("fallback", "frozen", "permanent_brake", "probing_brake")}
        for i, (seed, kind, trace) in enumerate(rows, start=phase * len(rows)):
            actions = {"fallback": fixed, "frozen": frozen[trace[0]],
                       "permanent_brake": permanent.choose(trace),
                       "probing_brake": probing.choose(trace)}
            outcomes = {name: episode(seed, kind, ACTIONS[name]) for name in set(actions.values())}
            for policy, chosen in actions.items():
                o = outcomes[chosen]
                scores[policy].update(cost=o["cost"], conflicts=o["conflicts"],
                                      committed=int(o["committed"]))
            a, b = actions["permanent_brake"], actions["probing_brake"]
            permanent.observe(a, outcomes[a]["conflicts"], i)
            scores["probing_brake"]["probes"] += int(probing.tripped_at is not None and b != fixed)
            probing.observe(b, outcomes[b]["conflicts"], i)
        phases.append(scores)
    return phases, probing.trips, probing.rearms


def measure():
    fixed, frozen, _ = fit(samples(TRAIN, 8, "train"))
    results = {}
    for scenario, schedule in SCENARIOS.items():
        totals, events = [None] * len(schedule), []
        for stream in range(STREAMS):
            phases, trips, rearms = one_stream(schedule, stream, fixed, frozen)
            events.append({"stream": stream, "trip_indices": trips, "rearm_indices": rearms})
            for index, phase in enumerate(phases):
                if totals[index] is None:
                    totals[index] = phase
                else:
                    for name, scores in phase.items():
                        totals[index][name].update(scores)
        results[scenario] = {
            "cue_accuracy_tenths": schedule,
            "phases": totals,
            "streams_tripped": sum(bool(e["trip_indices"]) for e in events),
            "streams_rearmed": sum(bool(e["rearm_indices"]) for e in events),
            "events": events,
        }
    return {"schema": "aspace.wp01.sparse-history-rearm.v1",
            "probe_stride": PROBE_STRIDE, "recovery_window": RECOVERY_WINDOW,
            "max_recovery_conflicts": MAX_RECOVERY_CONFLICTS, "streams": STREAMS,
            "worlds_per_stream_phase": 2 * PAIRS_PER_PHASE,
            "training_seeds_inclusive": [TRAIN.start, TRAIN.stop - 1],
            "test_seeds_inclusive": [10000, 10000 + STREAMS * 3 * PAIRS_PER_PHASE - 1],
            "results": results,
            "limits": "Schedules reuse matching worlds and phase ordering. All decisions share the "
                      "same oracle continuation and use only their observed repair conflicts. "
                      "Probe costs are included in simulator cost, not CPU or real-world cost. "
                      "No hidden regime input, topology holdout, Nano, JEPA or production actions."}


if __name__ == "__main__":
    print(json.dumps(measure(), sort_keys=True, indent=2))
