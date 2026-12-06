"""Read-only preflight for a full-file update to the existing Muse journal.

Pass the pinned HEAD and the full candidate file. Exit 0 means strict append,
10 means unchanged (skip write), 2 means rejected. The writer still needs an
atomic expected-head update and readback; this command never writes to Git.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

JOURNAL = "00_Memoire/WORKGRAPH-MUSE.md"


def validate(before, candidate):
    """Compare bytes without normalizing history or revealing journal text."""
    if not before or not before.endswith(b"\n"):
        raise ValueError("source journal is missing or lacks its final newline")
    if not candidate.startswith(before):
        raise ValueError("candidate rewrites existing journal bytes")
    suffix = candidate[len(before):]
    if suffix:
        text = suffix.decode("utf-8")
        if not text.strip() or not text.endswith("\n") or "\x00" in text:
            raise ValueError("append must contain complete, nonempty UTF-8 lines")
    return {
        "status": "append" if suffix else "unchanged",
        "base_sha256": hashlib.sha256(before).hexdigest(),
        "candidate_sha256": hashlib.sha256(candidate).hexdigest(),
        "appended_bytes": len(suffix),
        "appended_lines": suffix.count(b"\n"),
    }


def preflight(repo, expected, candidate):
    if not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", expected):
        raise ValueError("expected-head must be a full lowercase Git commit ID")

    def git(*args):
        return subprocess.check_output(
            ["git", "-C", str(repo), *args], stderr=subprocess.PIPE, timeout=10,
        )

    if git("rev-parse", "--verify", "HEAD").decode("ascii").strip() != expected:
        raise ValueError("HEAD changed, reconstruct the append from the new tip")
    base = git("cat-file", "blob", f"{expected}:{JOURNAL}")
    result = validate(base, candidate)
    if git("rev-parse", "--verify", "HEAD").decode("ascii").strip() != expected:
        raise ValueError("HEAD changed during preflight")
    return {**result, "expected_head": expected, "path": JOURNAL}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, required=True)
    p.add_argument("--expected-head", required=True)
    p.add_argument("--candidate", type=Path, required=True)
    args = p.parse_args()
    try:
        receipt = preflight(args.repo, args.expected_head, args.candidate.read_bytes())
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        receipt = {"status": "rejected", "reason": (
            "cannot read pinned journal" if isinstance(exc, subprocess.SubprocessError)
            else "invalid or unreadable candidate" if isinstance(exc, (OSError, UnicodeError))
            else str(exc))}
    print(json.dumps(receipt, sort_keys=True))
    return {"append": 0, "unchanged": 10, "rejected": 2}[receipt["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
