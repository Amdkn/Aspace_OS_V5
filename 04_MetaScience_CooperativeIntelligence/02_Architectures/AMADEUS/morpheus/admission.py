"""Morpheus preflight: check transition metadata before feature extraction.

Inputs are metadata only. The caller must supply receipts from an independently
reviewed, trusted registry; this module does not sign receipts, inspect data,
verify privacy, load payloads, or confer authority to export or train.
"""
from __future__ import annotations

import hashlib
import json
import re

_SPLITS = ("train", "validation", "test")
_RECEIPT_FIELDS = {"artifact_sha256", "tier", "source_kind"}
_ROW_FIELDS = {
    "artifact_sha256", "content_sha256", "trajectory_id", "split",
    "feature_latest_at", "decision_at", "target_observed_at",
}
_SHA = re.compile(r"[0-9a-f]{64}")
_TRAINING_SOURCES = ("human_observed_transition", "independently_verified_transition")


def _digest(value):
    return isinstance(value, str) and _SHA.fullmatch(value) is not None


def preflight(rows, reviewed_receipts, *, mode):
    """Return a deterministic list of problems; empty means metadata passes.

    Timestamps are nonnegative integer UTC Unix milliseconds on one clock.
    content_sha256 is the reviewed canonical transition payload hash excluding
    split and row/trajectory identifiers. mode='fixture' accepts only reviewed
    verified simulator traces; mode='training' rejects them and agent traces.
    """
    if mode not in ("fixture", "training"):
        return ["unsupported mode"]
    if not isinstance(rows, list) or not rows or not isinstance(reviewed_receipts, dict):
        return ["expected non-empty row list and receipt mapping"]

    errors = []
    trajectory_split = {}
    seen_content = set()
    spans = {split: [] for split in _SPLITS}
    for idx, row in enumerate(rows):
        at = f"row[{idx}]"
        if not isinstance(row, dict) or row.keys() != _ROW_FIELDS:
            errors.append(f"{at}: unexpected metadata shape")
            continue
        artifact, content = row["artifact_sha256"], row["content_sha256"]
        if not _digest(artifact) or not _digest(content):
            errors.append(f"{at}: invalid SHA-256")
            continue
        r = reviewed_receipts.get(artifact)
        if not isinstance(r, dict) or r.keys() != _RECEIPT_FIELDS or r["artifact_sha256"] != artifact:
            errors.append(f"{at}: no matching reviewed receipt")
        elif mode == "fixture":
            if r["source_kind"] != "deterministic_simulator" or r["tier"] != "verified":
                errors.append(f"{at}: not an eligible simulator fixture")
        elif (r["tier"] not in ("gold", "verified")
              or r["source_kind"] not in _TRAINING_SOURCES):
            errors.append(f"{at}: source not admitted for training")

        split, trajectory = row["split"], row["trajectory_id"]
        if split not in _SPLITS or not isinstance(trajectory, str) or not trajectory.strip():
            errors.append(f"{at}: invalid split or trajectory")
            continue
        if trajectory_split.setdefault(trajectory, split) != split:
            errors.append(f"{at}: trajectory crosses splits")
        if content in seen_content:
            errors.append(f"{at}: duplicate transition content")
        seen_content.add(content)

        feature, decision, target = (row[k] for k in
                                     ("feature_latest_at", "decision_at", "target_observed_at"))
        if any(type(n) is not int or n < 0 for n in (feature, decision, target)):
            errors.append(f"{at}: timestamps must be nonnegative UTC milliseconds")
            continue
        if not feature <= decision < target:
            errors.append(f"{at}: invalid temporal order")
            continue
        spans[split].append((feature, target))

    if any(not spans[split] for split in _SPLITS):
        errors.append("missing valid rows in a required split")
    for left, right in zip(_SPLITS, _SPLITS[1:]):
        if spans[left] and spans[right] and max(t for _, t in spans[left]) >= min(f for f, _ in spans[right]):
            errors.append(f"temporal overlap: {left}/{right}")
    return errors


_MAX_MANIFEST_BYTES = 8 * 1024 * 1024


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON member")
        result[key] = value
    return result


def _invalid_constant(_):
    raise ValueError("non-finite JSON constant")


def preflight_bundle(manifest, approved_manifest_sha256, artifact_bytes,
                     reviewed_receipts, *, mode):
    """Bind preflight to approved manifest bytes and each referenced artifact.

    The caller must obtain the manifest digest and receipts from its independent
    review channel, not from the bundle being checked. The trusted manifest
    carries the row-to-artifact mapping; artifacts are hashed without decoding.
    This verifies integrity, not authorship or permission to use the data.
    """
    if not isinstance(manifest, bytes) or len(manifest) > _MAX_MANIFEST_BYTES:
        return ["expected bounded manifest bytes"]
    if not _digest(approved_manifest_sha256):
        return ["missing approved manifest digest"]
    if hashlib.sha256(manifest).hexdigest() != approved_manifest_sha256:
        return ["manifest bytes do not match the approved digest"]
    try:
        rows = json.loads(manifest.decode("utf-8"), object_pairs_hook=_unique_object,
                          parse_constant=_invalid_constant)
    except (ValueError, RecursionError):
        return ["invalid manifest JSON"]
    errors = preflight(rows, reviewed_receipts, mode=mode)
    if errors:
        return errors
    if not isinstance(artifact_bytes, dict):
        return ["expected artifact byte mapping"]
    # Dict preserves first occurrence; each artifact is hashed once.
    needed = dict.fromkeys(row["artifact_sha256"] for row in rows)
    for idx, digest in enumerate(needed):
        payload = artifact_bytes.get(digest)
        if not isinstance(payload, bytes) or hashlib.sha256(payload).hexdigest() != digest:
            errors.append(f"artifact[{idx}]: missing or byte digest mismatch")
    return errors
