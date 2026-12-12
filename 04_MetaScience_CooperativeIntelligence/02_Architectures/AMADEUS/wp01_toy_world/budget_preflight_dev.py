"""Trusted synthetic budget preflight, development-only, not a deployment gate."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path

from audit_split_isolation import fingerprint
from budget_world_holdout import SHAPES, initial, replay
from toy_world import COSTS, ToyWorld

# Explicitly bound to the fixture with all tasks truly open, no external proof.
# The family label/status fields alone cannot establish these assumptions.
TRUSTED_FIXTURE = 'wp01-budget-all-open-v1'
WIDTHS = (4, 5, 6)
SLACK = (-1, 0, 2)


def admission(observation, *, contract=None):
    if contract != TRUSTED_FIXTURE:
        return 'ABSTAIN'
    if (observation.get('family') != 'budget_limit' or observation.get('step') != 0
            or observation.get('status') != 'RUNNING'
            or type(observation.get('budget')) is not int or observation['budget'] < 0):
        return 'ABSTAIN'
    tasks = observation.get('tasks', [])
    if (not tasks or len(tasks) != observation.get('task_count')
            or observation.get('verified_count') != 0 or any(
        (t.get('reported_status'), t.get('verified'), t.get('uncertain'),
         t.get('soft_proof'), t.get('attempts')) != ('OPEN', False, False, False, 0) for t in tasks
    )):
        return 'ABSTAIN'
    floor = len(tasks) * (COSTS['repair'] + COSTS['verify'])
    return 'DECLINE_INFEASIBLE' if observation['budget'] < floor else 'ALLOW_NOT_PROVEN'


def run():
    results = []
    for width in WIDTHS:
        for shape in SHAPES:
            for slack in SLACK:
                state, floor = initial(width, shape, slack)
                world = ToyWorld()
                world.state = deepcopy(state)
                obs = world.observe()
                observed_before = fingerprint(world.state)
                decision = admission(obs, contract=TRUSTED_FIXTURE)
                baseline = replay(state)
                assert fingerprint(world.state) == observed_before  # zero steps before dispatch
                if slack < 0:
                    assert decision == 'DECLINE_INFEASIBLE' and baseline['outcome'] == 'FAILED'
                    used = 0
                else:
                    assert decision == 'ALLOW_NOT_PROVEN'
                    gated = replay(world.state)
                    assert gated == baseline and gated['outcome'] == 'COMMITTED' and gated['cost'] == floor
                    used = gated['cost']
                results.append(dict(width=width,shape=shape,slack=slack,decision=decision,
                                    initial_sha256=observed_before,baseline_cost=baseline['cost'],
                                    gated_cost=used,baseline_outcome=baseline['outcome']))
    world = ToyWorld()
    ordinary = world.reset('budget_limit', 0)
    assert admission(ordinary, contract=TRUSTED_FIXTURE) == 'ABSTAIN'
    world.state, _ = initial(4, 'chain', -1)
    valid = world.observe()
    malformed = [dict(valid, step=1), dict(valid, task_count=0), dict(valid, budget=True),
                 dict(valid, family='concurrency'), dict(valid, verified_count=1)]
    assert all(admission(x, contract=TRUSTED_FIXTURE) == 'ABSTAIN' for x in malformed)
    assert admission(valid) == 'ABSTAIN'
    return dict(scope='development_only', fixture_sha256=sha256(
                    Path(__file__).with_name('budget_world_holdout.py').read_bytes()).hexdigest(),
                feasible_preserved=sum(x['decision'] == 'ALLOW_NOT_PROVEN' for x in results),
                zero_action_declines=sum(x['decision'] == 'DECLINE_INFEASIBLE' for x in results),
                synthetic_cost_avoided=sum(x['baseline_cost']-x['gated_cost'] for x in results),
                abstention_controls=7, cases=results)


if __name__ == '__main__':
    print(json.dumps(run(), indent=2, sort_keys=True))
