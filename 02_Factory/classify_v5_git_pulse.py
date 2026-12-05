"""Classify observed V5 Git activity without declaring delivery from commits.

JSON stdin: [{ref, sha, paths}]. Supply complete path lists relative to each commit's first parent;
an absent or empty list has unknown scope unless the same SHA supplies it.
The caller must establish that each listed branch contains the commit. No Git/network/dispatch effects.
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
        "pulse_only": set(), "scope_unverified": set(), "also_observed_on_master": set(),
    }
    changes_by_sha = {}
    seen = set()
    for row in rows:
        ref, sha, paths = row["ref"], row["sha"], row.get("paths")
        if not isinstance(ref, str) or not ref or ref.strip() != ref:
            raise ValueError("expected a nonempty branch name")
        if ref.startswith("refs/"):
            if not ref.startswith("refs/heads/"):
                raise ValueError("only branch refs are accepted")
            ref = ref.removeprefix("refs/heads/")
        if not ref or not isinstance(sha, str) or re.fullmatch(r"[a-f0-9]{40}", sha) is None:
            raise ValueError("expected an exact Git SHA and a nonempty branch name")
        if paths is not None and (not isinstance(paths, list) or any(
                not isinstance(path, str) or not path for path in paths)):
            raise ValueError("paths must be absent or an array of paths")
        normalized = frozenset(paths or [])
        known = changes_by_sha.get(sha)
        if known and normalized and known != normalized:
            raise ValueError(f"contradictory paths for {sha}")
        changes_by_sha[sha] = normalized or known
        seen.add((ref, sha))
    canonical = {sha for ref, sha in seen if ref == "master"}
    for ref, sha in seen:
        paths = changes_by_sha[sha]
        bucket = ("scope_unverified" if not paths else "pulse_only" if paths == {PULSE_PATH}
                  else "canonical_change" if ref == "master"
                  else "also_observed_on_master" if sha in canonical else "branch_candidate")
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
