"""Compare two archived WP-C decision sets without counting repeated questions."""

import argparse
import hashlib
import hmac
import io
import json
import zipfile
from pathlib import Path

MAX_BYTES = 4 * 1024 * 1024
KEY = ("family", "question_id", "role", "model_revision")


def load_archive(path, digest):
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES or not hmac.compare_digest(hashlib.sha256(raw).hexdigest(), digest):
        raise ValueError("archive size or expected SHA-256 mismatch")
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        matches = [i for i in archive.infolist() if i.filename == "estimates.jsonl"]
        if len(matches) != 1 or matches[0].file_size > MAX_BYTES:
            raise ValueError("expected one bounded estimates.jsonl")
        rows = {}
        with archive.open(matches[0]) as stream:
            for line in stream:
                row = json.loads(line)
                if not isinstance(row, dict) or any(not isinstance(row.get(k), str) or not row[k] for k in KEY):
                    raise ValueError("estimate missing scoped identity")
                key = tuple(row[k] for k in KEY)
                if (key in rows or type(row.get("abstained")) is not bool
                        or not isinstance(row.get("decision"), dict)
                        or not isinstance(row.get("distribution"), list)):
                    raise ValueError("duplicate or invalid estimate")
                probabilities = {}
                for outcome in row["distribution"]:
                    if (not isinstance(outcome, dict) or not isinstance(outcome.get("id"), str)
                            or outcome["id"] in probabilities or type(outcome.get("p")) not in (int, float)
                            or not 0 <= outcome["p"] <= 1):
                        raise ValueError("invalid distribution")
                    probabilities[outcome["id"]] = outcome["p"]
                rows[key] = (row["decision"], row["abstained"], probabilities)
    return rows


# Reporting threshold only; exact differences remain visible.
NUMERIC_REPORT_TOLERANCE = 1e-6


def compare(previous, current):
    old_questions = {k[:2] for k in previous}
    new_questions = {k[:2] for k in current}
    shared = previous.keys() & current.keys()
    numeric_only = 0
    max_delta = 0.0
    changed = sum(previous[key] != current[key] for key in shared)
    for key in shared:
        old_decision, old_abstained, old_p = previous[key]
        new_decision, new_abstained, new_p = current[key]
        if old_p.keys() != new_p.keys():
            continue
        delta = max((abs(old_p[k] - new_p[k]) for k in old_p), default=0.0)
        max_delta = max(max_delta, delta)
        if (0 < delta <= NUMERIC_REPORT_TOLERANCE
                and old_decision == new_decision and old_abstained == new_abstained):
            numeric_only += 1
    return {
        "schema": "aspace.wp_c.overlap.v1",
        "previous_questions": len(old_questions),
        "current_questions": len(new_questions),
        "new_questions": len(new_questions - old_questions),
        "retired_questions": len(old_questions - new_questions),
        "shared_estimates": len(shared),
        "new_estimate_keys": len(current.keys() - previous.keys()),
        "changed_shared_estimates": changed,
        "within_tolerance_probability_only_estimates": numeric_only,
        "other_changed_shared_estimates": changed - numeric_only,
        "max_comparable_probability_delta": max_delta,
        "probability_reporting_tolerance": NUMERIC_REPORT_TOLERANCE,
        "label_accuracy_evaluated": False,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("previous", type=Path)
    p.add_argument("current", type=Path)
    p.add_argument("--previous-sha256", required=True)
    p.add_argument("--current-sha256", required=True)
    args = p.parse_args()
    try:
        old = load_archive(args.previous, args.previous_sha256)
        new = load_archive(args.current, args.current_sha256)
    except (ValueError, OSError, zipfile.BadZipFile, RecursionError, RuntimeError):
        p.error("invalid shadow archive or digest")
    print(json.dumps(compare(old, new), sort_keys=True))


if __name__ == "__main__":
    main()
