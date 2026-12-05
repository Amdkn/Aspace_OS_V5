"""WP01 conflict-only drift brake. All actions remain inside the toy simulator."""
from collections import Counter, deque
import json
from random import Random

from causal_history_control import episode
from learned_history_baseline import ACTIONS, TRAIN, fit, samples


WINDOW, TRIP = 24, 12


class DriftBrake:
    def __init__(self, fixed, history):
        self.fixed = fixed
        self.history = history
        self.repair_receipts = deque(maxlen=WINDOW)
        self.tripped_at = None

    def choose(self, trace):
        return self.fixed if self.tripped_at is not None else self.history[trace[0]]

    def observe(self, action, conflicts, index):
        if self.tripped_at is not None or action != "repair":
            return
        self.repair_receipts.append(int(conflicts > 0))
        if len(self.repair_receipts) == WINDOW and sum(self.repair_receipts) >= TRIP:
            self.tripped_at = index


def simulate(reliabilities, fixed, history):
    brake = DriftBrake(fixed, history)
    phases = []
    index = 0
    for phase, reliability in enumerate(reliabilities):
        seeds = range(3000 + phase * 200, 3200 + phase * 200)
        rows = list(samples(seeds, reliability, f"drift-test-{phase}"))
        Random(f"wp01-order-{phase}").shuffle(rows)
        totals = {k: Counter() for k in ("current_only", "history_frozen", "history_braked")}
        for seed, kind, trace in rows:
            actions = {"current_only": fixed, "history_frozen": history[trace[0]],
                       "history_braked": brake.choose(trace)}
            outcomes = {a: episode(seed, kind, ACTIONS[a]) for a in set(actions.values())}
            for model, a in actions.items():
                outcome = outcomes[a]
                totals[model].update(cost=outcome["cost"], conflicts=outcome["conflicts"],
                                     committed=int(outcome["committed"]))
            selected = actions["history_braked"]
            brake.observe(selected, outcomes[selected]["conflicts"], index)
            index += 1
        phases.append({"worlds": len(rows), "nominal_cue_accuracy": reliability / 10,
                       "policies": {k: dict(v) for k, v in totals.items()}})
    return {"phases": phases, "trip_at_zero_based_episode": brake.tripped_at}


def measure():
    fixed, history, _ = fit(samples(TRAIN, 8, "train"))
    if fixed != "reassign":
        raise AssertionError("expected the previously frozen reassign fallback")
    return {
        "schema": "aspace.wp01.conflict-drift-brake.v1",
        "trip_threshold": TRIP,
        "repair_receipt_window": WINDOW,
        "stable": simulate([8, 8, 8], fixed, history),
        "inverted_then_restored": simulate([8, 2, 8], fixed, history),
        "limits": "Synthetic schedules, matched seeds, one first-step choice per world, "
                  "full oracle continuation. Brake sees only conflicts after chosen repairs, "
                  "not latent labels or counterfactual outcomes. No auto-rearm or learned threshold.",
    }


if __name__ == "__main__":
    print(json.dumps(measure(), sort_keys=True, indent=2))
