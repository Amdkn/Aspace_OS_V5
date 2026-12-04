"""Verify the V5 append-only memory log against an explicit Git commit."""
import argparse
from pathlib import Path
import re
import subprocess
import sys

LOG = "00_Memoire/bundle/log.md"


class GuardError(Exception):
    pass


def git(root, *args):
    try:
        p = subprocess.run(["git", *args], cwd=root, capture_output=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise GuardError("Git is unavailable or timed out") from exc
    if p.returncode:
        raise GuardError("missing or unreadable Git baseline/entry")
    return p.stdout


def commit(root, ref):
    digest = git(root, "rev-parse", "--verify", "--end-of-options", ref+"^{commit}").strip()
    if not re.fullmatch(rb"(?:[0-9a-f]{40}|[0-9a-f]{64})", digest):
        raise GuardError("Git ref did not resolve to a full commit identifier")
    return digest.decode("ascii")


def blob(root, ref):
    return git(root, "cat-file", "blob", f"{ref}:{LOG}")


def is_append(original, candidate):
    if not candidate.startswith(original):
        return False
    suffix = candidate[len(original):]
    return (not original or not suffix or original.endswith(b"\n")
            or suffix.startswith((b"\n", b"\r\n")))


def check(root, base):
    base_id, head_id = commit(root, base), commit(root, "HEAD")
    original = blob(root, base_id)
    for name, known in (("HEAD", blob(root, head_id)), ("Git index", blob(root, ""))):
        if not is_append(original, known):
            raise GuardError(f"{name} modified the existing append-only log")
        original = known
    path = root / LOG
    if not path.is_file() or path.is_symlink():
        raise GuardError("working-tree log is missing or is not a regular file")
    try:
        local = path.read_bytes()
    except OSError as exc:
        raise GuardError("working-tree log cannot be read") from exc
    # A Windows checkout can render a stored LF blob uniformly as CRLF.
    # Only the working tree may be normalized; committed/indexed bytes are strict.
    if not is_append(original, local):
        lf = local.replace(b"\r\n", b"\n")
        if b"\r\n" in original or b"\n" in local.replace(b"\r\n", b"") or not is_append(original, lf):
            raise GuardError("working tree modified the existing append-only log")
    return base_id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="HEAD", help="Existing Git commit to verify against")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    try:
        base_id = check(args.root, args.base)
    except GuardError as exc:
        print(f"Append-only log: FAIL ({exc})", file=sys.stderr)
        return 1
    print(f"Append-only log: PASS (base {base_id})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
