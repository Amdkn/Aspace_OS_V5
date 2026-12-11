"""Deterministic, offline checkpoint replay for the Néo ADR-007 prototype."""
from hashlib import sha256
import json
import re

GENESIS = "0" * 64
NEXT = {
    ("queued", "start"): "running",
    ("running", "record"): "verifying",
    ("verifying", "retry"): "running",
    ("verifying", "accept"): "committed",
}
FIELDS = {"id", "previous", "action", "evidence"}


def digest(item):
    return sha256(json.dumps(item, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=True).encode("ascii")).hexdigest()


def hex_digest(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def replay(events, approved_evidence=(), expected_head=None):
    """Return state and journal head. Does not perform or authorize any action.

    Approved evidence and an optional pinned head come from the caller, not
    the journal. A digest cannot establish the quality of the original proof.
    """
    approved = frozenset(approved_evidence)
    state, head = "queued", GENESIS
    seen = {}
    for event in events:
        if not isinstance(event, dict) or event.keys() != FIELDS:
            raise ValueError("invalid event fields")
        event_id, parent, action, evidence = (event[k] for k in
                                             ("id", "previous", "action", "evidence"))
        if not isinstance(event_id, str) or not event_id.strip():
            raise ValueError("invalid event id")
        if not hex_digest(parent) or not isinstance(action, str):
            raise ValueError("invalid event values")
        if evidence is not None and not hex_digest(evidence):
            raise ValueError("invalid evidence digest")
        if (action == "accept") != (evidence is not None):
            raise ValueError("only acceptance carries an evidence digest")
        fingerprint = digest(event)
        if event_id in seen:
            if seen[event_id] != fingerprint:
                raise ValueError("conflicting duplicate event")
            continue
        if parent != head:
            raise ValueError("divergent journal")
        next_state = NEXT.get((state, action))
        if next_state is None:
            raise ValueError("invalid transition")
        if action == "accept" and evidence not in approved:
            raise ValueError("unapproved evidence")
        seen[event_id], head, state = fingerprint, fingerprint, next_state
    if expected_head is not None and (not hex_digest(expected_head) or expected_head != head):
        raise ValueError("journal head mismatch")
    return state, head
