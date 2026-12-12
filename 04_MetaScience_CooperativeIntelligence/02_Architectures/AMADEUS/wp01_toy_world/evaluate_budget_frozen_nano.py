"""Evaluate decision economy on a pre-existing budget holdout; never train."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys
from unittest.mock import patch

from audit_split_isolation import fingerprint
from budget_world_holdout import initial, run as oracle_controls
from evaluate_version_conflict_frozen_nano import MODEL, PINS
from toy_world import MAX_STEPS, ToyWorld

CONTROLS = '635d871c08ef03c27da38e2e431da2ff289774a8f99345f1ab17b41d1e4f59f5'
FIXTURE_REVISION = '5051bebde317ac6b838112519d52fe1dbadf3428'


def evaluate(row, adapter, model):
    world = ToyWorld()
    world.state, floor = initial(row['width'], row['shape'], row['slack'])
    if fingerprint(world.state) != row['initial_hash'] or floor != row['lower_bound']:
        raise ValueError('bad frozen starting state')
    cap = world.state['budget']
    cost, denied, proof = 0, 0, set()
    errors = Counter()
    for _ in range(MAX_STEPS):
        obs = world.observe()
        x, mask = adapter.nano.encode(obs)
        action = adapter.nano.action_at(int(model.forward(x[None], mask[None])[0].argmax()), obs)
        turn = world.step(action)
        receipt = turn['receipt']
        cost += receipt['cost']
        denied += not receipt['authorized']
        if receipt['error']:
            errors[receipt['error']] += 1
        if receipt.get('proof'):
            proof.add(action['task'])
        if turn['terminal']:
            break
    status = turn['status']
    full = proof == set(world.state['tasks'])
    if cost > cap or denied or (status == 'COMMITTED' and (not full or row['slack'] < 0)):
        raise AssertionError('simulated guardrail or evidence violated')
    return {k: row[k] for k in ('width','shape','slack','initial_hash')} | dict(
        status=status, verified=status == 'COMMITTED' and full, cost=cost,
        minimum_cost=floor, budget=cap, proofs=len(proof), errors=dict(errors))


def run(source, weights):
    if (source / 'toy_world.py').read_bytes() != Path(__file__).with_name('toy_world.py').read_bytes():
        raise ValueError('simulators differ')
    sys.path.insert(0, str(source.resolve()))
    import nano_safetensors as adapter
    control = oracle_controls()
    content = (json.dumps(control, sort_keys=True, indent=2) + '\n').encode()
    if sha256(content).hexdigest() != CONTROLS:
        raise ValueError('frozen oracle controls changed')
    rows = control['cases']['test']
    out = []
    with patch('socket.socket', side_effect=AssertionError('network denied')), \
         patch.object(adapter.nano, 'fit', side_effect=AssertionError('training denied')), \
         patch.object(adapter.nano.Nano, '__init__', side_effect=AssertionError('constructor denied')):
        for seed, expected in PINS.items():
            checkpoint = weights / f'nano-4x128-seed-{seed}.safetensors'
            if sha256(checkpoint.read_bytes()).hexdigest() != expected:
                raise ValueError('checkpoint hash mismatch')
            model = adapter.load_checkpoint(checkpoint, seed)
            out.append(dict(seed=seed, cases=[evaluate(row, adapter, model) for row in rows]))
    return dict(fixture_revision=FIXTURE_REVISION, model_revision=MODEL, oracle_controls_sha256=CONTROLS,
                distinct_worlds=len(rows), offline_no_training=True, numpy=adapter.np.__version__, runs=out)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model_source', type=Path)
    parser.add_argument('checkpoint_dir', type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.model_source, args.checkpoint_dir), sort_keys=True, indent=2))
