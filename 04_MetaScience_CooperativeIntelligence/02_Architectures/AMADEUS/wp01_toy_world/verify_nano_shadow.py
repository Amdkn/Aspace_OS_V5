"""Replay Nano's advice on independent V5 oracle snapshots, without dispatch.

OPENBLAS_NUM_THREADS=1 python verify_nano_shadow.py LOCAL_CHECKPOINT_DIR
"""
from __future__ import annotations

import argparse
from collections import Counter
from copy import deepcopy
import hashlib
import json
from pathlib import Path
from unittest.mock import patch

from benchmark_nano_controls import domain
from dataset_structural_holdout import episode, replay
from nano_safetensors import load_checkpoint
from nano_shadow import check, observe, snapshot_sha256
from toy_world import ALL_ACTIONS, ToyWorld, oracle_policy


def emit(snapshot, action):
    return {"snapshot_sha256": snapshot_sha256(snapshot), "action": action}


def run(weights):
    # Separately produce/replay the reference trajectories before starting the
    # observer. Nano's suggestions never control which snapshots are sampled.
    references = [episode(f, s, "test", oracle_policy) for f, s in domain("test")]
    assert all(replay(r) == r["trajectory_hash"] for r in references)
    cases = [(r["episode_id"], row) for r in references for row in r["steps"]]
    measurements = []
    digests = []
    with patch.object(ToyWorld, "step", side_effect=AssertionError("dispatch attempted")), \
         patch("socket.socket", side_effect=AssertionError("network attempted")):
        for seed in (17, 23, 41):
            model = load_checkpoint(weights / f"nano-4x128-seed-{seed}.safetensors", seed)
            verdicts, matches = Counter(), 0
            for mission, row in cases:
                snapshot = row["observation"]
                before = snapshot_sha256(snapshot)
                report = observe(model, snapshot, permitted=ALL_ACTIONS)
                assert report["snapshot_sha256"] == before == snapshot_sha256(snapshot)
                assert not report["dispatched"]
                verdicts[report["verdict"]] += 1
                matches += report["action"] == row["action"]
                digests.append([seed, mission, row["t"], report])
                assert check(report_to_proposal(report), snapshot) == "capability_denied"
            measurements.append({"seed": seed, "verdicts": dict(verdicts),
                                 "oracle_action_matches": matches})
        snap = cases[0][1]["observation"]
        wait = emit(snap, {"name": "wait"})
        stale = {**snap, "step": snap["step"] + 1}
        zero = {**snap, "budget": 0}
        terminal = {**snap, "status": "COMMITTED"}
        task = snap["tasks"][0]["id"]
        negative = {
            "stale": (wait, stale, "stale_snapshot"),
            "no_capability": (emit(snap, {"name": "repair", "task": task}), snap, "capability_denied"),
            "out_of_budget": (emit(zero, {"name": "wait"}), zero, "insufficient_budget"),
            "terminal": (emit(terminal, {"name": "wait"}), terminal, "mission_not_running"),
            "forged_authority": ({**wait, "permitted": ["wait"]}, snap, "invalid_proposal"),
            "unknown_task": (emit(snap, {"name": "test", "task": "not-present"}), snap, "unknown_task"),
            "malformed_action": (emit(snap, {"name": "wait", "task": task}), snap, "invalid_action"),
        }
        bad_version = deepcopy(snap)
        bad_version["tasks"][0].update(deps=[], soft_proof=False, verified=False, service="svc_a")
        svc = next(v for v in bad_version["services"] if v["id"] == "svc_a")
        svc.update(up=True, observed_version=svc["version"] - 1)
        negative["stale_service"] = (emit(bad_version, {"name": "repair", "task": task}),
                                     bad_version, "version_conflict")
        for label, (proposal, current, expected) in negative.items():
            before = snapshot_sha256(current)
            caps = ("wait",) if label == "no_capability" else ALL_ACTIONS
            assert check(proposal, current, permitted=caps) == expected, label
            assert snapshot_sha256(current) == before
        assert check(wait, snap, permitted=ALL_ACTIONS) == "admissible"
    return {"mode": "observation_only", "distinct_test_missions": len(references),
            "oracle_snapshot_rows": len(cases), "proposals": len(digests), "dispatches": 0,
            "negative_probe_results": {k: v[2] for k, v in negative.items()},
            "runs": measurements,
            "trace_sha256": hashlib.sha256(json.dumps(digests, sort_keys=True).encode()).hexdigest()}


def report_to_proposal(report):
    return {key: report[key] for key in ("snapshot_sha256", "action")}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("checkpoint_dir", type=Path)
    print(json.dumps(run(cli.parse_args().checkpoint_dir), sort_keys=True))
