"""Classify observed V5 Git activity without declaring delivery from commits.

JSON stdin: [{ref, sha, paths}]. Supply complete per-commit path lists;
an absent or empty list has unknown scope. No Git/network/dispatch effects.
"""
import json
import re
import sys

PULSE_PATH = "00_Memoire/WORKGRAPH-MUSE.md"


def summarize(rows):
    if not isinstance(rows, list):
        raise ValueError("expected an array of Git observations")
    groups = {
        "canonical_change": set(), "branch_candidate": set(),
        "pulse_only": set(), "scope_unverified": set(),
    }
    seen = {}
    for row in rows:
        ref, sha, paths = row["ref"], row["sha"], row.get("paths")
        if (not isinstance(ref, str) or not ref or not isinstance(sha, str)
                or re.fullmatch(r"[a-f0-9]{40}", sha) is None):
            raise ValueError("expected an exact Git SHA and a nonempty ref")
        key = (ref, sha)
        if paths is not None and (not isinstance(paths, list) or any(
                not isinstance(path, str) or not path for path in paths)):
            raise ValueError("paths must be absent or an array of paths")
        normalized = frozenset(paths or [])
        if key in seen and seen[key] and normalized and seen[key] != normalized:
            raise ValueError(f"contradictory paths for {sha} on {ref}")
        seen[key] = normalized or seen.get(key, normalized)
    for (ref, sha), paths in seen.items():
        bucket = ("scope_unverified" if not paths else "pulse_only" if paths == {PULSE_PATH}
                  else "canonical_change" if ref in {"master", "refs/heads/master"}
                  else "branch_candidate")
        groups[bucket].add((ref, sha))
    return {
        "classification": {label: [{"ref": ref, "sha": sha} for ref, sha in sorted(observed)]
                           for label, observed in groups.items()},
        "delivery_verified": False, "work_stalled": None,
    }


def main():
    try:
        print(json.dumps(summarize(json.load(sys.stdin)), sort_keys=True))
        return 0
    except (KeyError, TypeError, ValueError) as exc:
        print(f"Invalid pulse evidence: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
