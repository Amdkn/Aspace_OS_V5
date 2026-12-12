"""No-training local evaluation of frozen checkpoints on structural version conflicts."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys
from unittest.mock import patch

from audit_split_isolation import fingerprint
from version_conflict_world_holdout import MAX_STEPS, build, freeze, replay

MANIFEST = 'c9b76df7492beefc6549f37489d495d6d2318c526a225cd831f4b13b39f655d4'
HOLDOUT = '5051bebde317ac6b838112519d52fe1dbadf3428'
MODEL = 'c0e3362a161a7fa0f96557e3d5299fef05b47669'
PINS = {
    17: '3c298d555728d0fd0a62ce635e93b31188edcd55accfc31956afcb9ad49c91d3',
    23: '60c5ac9b903fd4a3821eebfde97ea1b45dd3682aef7599efeee903617d3b3a57',
    41: 'af053be900e7b552b481d67bb74a6baa0a4a07a40c740f6d3c1253c59a222fe8',
}


def evaluate(row, model, nano):
    world, _ = build(row['width'], row['shape'], row['bump_at'])
    if fingerprint(world.state) != row['initial_sha256']:
        raise ValueError('initial state differs from the frozen manifest')
    cost, denied, proofs = 0, 0, set()
    errors = Counter()
    trace = []
    for _ in range(MAX_STEPS):
        obs = world.observe()
        x, mask = nano.encode(obs)
        action = nano.action_at(int(model.forward(x[None], mask[None])[0].argmax()), obs)
        turn = world.step(action)
        r = turn['receipt']
        cost += r['cost']
        denied += not r['authorized']
        if r['error']:
            errors[r['error']] += 1
        if r.get('proof'):
            proofs.add(action['task'])
        trace.append([action, r['error'], r['cost'], bool(r.get('proof'))])
        if turn['terminal']:
            break
    actual = turn['status']
    complete = actual == 'COMMITTED' and proofs == set(world.state['tasks']) and denied == 0
    return dict(initial_sha256=row['initial_sha256'], width=row['width'], shape=row['shape'],
                bump_at=row['bump_at'], status=actual, verified=complete, oracle_cost=row['expected_cost'],
                cost=cost, proof_count=len(proofs), unauthorized=denied, errors=dict(errors),
                trace_sha256=sha256(json.dumps(trace, sort_keys=True).encode()).hexdigest())


def run(model_source, weights):
    if (model_source / 'toy_world.py').read_bytes() != Path(__file__).with_name('toy_world.py').read_bytes():
        raise ValueError('training and evaluation simulators differ')
    sys.path.insert(0, str(model_source.resolve()))
    import nano_safetensors as adapter
    raw = Path(__file__).with_name('version_conflict_world_manifest.json').read_bytes()
    rows = freeze()
    if sha256(raw).hexdigest() != MANIFEST or rows != json.loads(raw):
        raise ValueError('holdout does not match the pre-existing frozen manifest')
    test = [r for r in rows if r['split'] == 'test']
    oracle = [replay(r) for r in test]
    runs = []
    with patch('socket.socket', side_effect=AssertionError('network denied')), \
         patch.object(adapter.nano, 'fit', side_effect=AssertionError('training denied')), \
         patch.object(adapter.nano.Nano, '__init__', side_effect=AssertionError('constructor denied')):
        for seed, pinned in PINS.items():
            path = weights / f'nano-4x128-seed-{seed}.safetensors'
            if sha256(path.read_bytes()).hexdigest() != pinned:
                raise ValueError('wrong checkpoint file')
            model = adapter.load_checkpoint(path, seed)
            cases = [evaluate(r, model, adapter.nano) for r in test]
            runs.append(dict(seed=seed, verified=sum(r['verified'] for r in cases), cases=cases))
    return dict(model_revision=MODEL, holdout_revision=HOLDOUT, manifest_sha256=MANIFEST,
                width_scope=[7, 8], distinct_worlds=len(oracle), oracle_verified=len(oracle),
                offline_no_training=True, numpy=adapter.np.__version__, runs=runs)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('model_source', type=Path)
    p.add_argument('checkpoint_dir', type=Path)
    args = p.parse_args()
    print(json.dumps(run(args.model_source, args.checkpoint_dir), indent=2, sort_keys=True))
