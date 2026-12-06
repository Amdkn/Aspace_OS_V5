"""AMADEUS Nano shadow-mode adapter. Local snapshots in, advisory verdict out.

This is an observation-only research interface for the V5 Toy World schema.
It never dispatches a proposal, advances a simulator, or emits a completion
receipt. A positive verdict only covers observable preconditions at a
particular snapshot, not execution success or access to the A0 runtime.
"""
from __future__ import annotations

import hashlib
import json

import numpy as np

from nano_4x128_cpu import action_at, encode
from toy_world import COSTS

_ACTION_FIELDS = {
    "wait": {"name"}, "test": {"name", "task"}, "verify": {"name", "task"},
    "repair": {"name", "task"}, "reassign": {"name", "task", "service"},
}


def snapshot_sha256(snapshot):
    wire = json.dumps(snapshot, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(wire.encode()).hexdigest()


def propose(model, snapshot):
    """No authority or executor is passed to the policy."""
    x, valid = encode(snapshot)
    scores = model.forward(x[None], valid[None])[0]
    if np.isnan(scores).any() or np.isposinf(scores).any() or not np.isfinite(scores).any():
        raise ValueError("non-finite policy output")
    return {"snapshot_sha256": snapshot_sha256(snapshot),
            "action": action_at(int(scores.argmax()), snapshot)}


def check(proposal, current_snapshot, *, permitted=()):
    """Evaluate observable preconditions against the caller's trusted snapshot.

    Capabilities come from the caller and default to deny. An admissible
    proposal does not predict hidden faults or future service transitions.
    """
    if not isinstance(proposal, dict) or set(proposal) != {"snapshot_sha256", "action"}:
        return "invalid_proposal"
    if proposal["snapshot_sha256"] != snapshot_sha256(current_snapshot):
        return "stale_snapshot"
    action = proposal["action"]
    name = action.get("name") if isinstance(action, dict) else None
    if (not isinstance(name, str) or name not in _ACTION_FIELDS
            or set(action) != _ACTION_FIELDS[name]
            or any(not isinstance(v, str) for v in action.values())):
        return "invalid_action"
    if name not in permitted:
        return "capability_denied"
    if current_snapshot["status"] != "RUNNING":
        return "mission_not_running"
    if current_snapshot["budget"] < COSTS[name]:
        return "insufficient_budget"
    if name == "wait":
        return "admissible"
    tasks = {t["id"]: t for t in current_snapshot["tasks"]}
    services = {s["id"]: s for s in current_snapshot["services"]}
    task = tasks.get(action["task"])
    if task is None:
        return "unknown_task"
    if name == "reassign" and action["service"] not in services:
        return "unknown_service"
    if name == "verify" and task["reported_status"] != "DONE":
        return "nothing_to_verify"
    if name == "repair":
        if task["verified"]:
            return "already_verified"
        if not task["soft_proof"] and not all(tasks[d]["verified"] for d in task["deps"]):
            return "dependencies_unverified"
        service = services.get(task["service"])
        if service is None or not service["up"]:
            return "service_unavailable"
        if service["observed_version"] != service["version"]:
            return "version_conflict"
    return "admissible"


def observe(model, snapshot, *, permitted=()):
    proposal = propose(model, snapshot)
    return {**proposal, "mode": "observation_only", "verdict": check(
        proposal, snapshot, permitted=permitted), "dispatched": False}
