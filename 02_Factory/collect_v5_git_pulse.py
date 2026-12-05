"""Generate V5 pulse evidence from a local Git graph, without fetching or writing."""
import argparse
import json
import re
import subprocess

from classify_v5_git_pulse import summarize


def git(repo, *args, ancestry=False):
    result = subprocess.run(
        ["git", "--no-replace-objects", "--no-optional-locks", "-C", str(repo), *args],
        capture_output=True, timeout=10, check=False,
    )
    if ancestry and result.returncode in (0, 1):
        return result.returncode == 0
    if result.returncode:
        raise ValueError(f"Git {args[0]} failed (exit {result.returncode})")
    return result.stdout


def branch_tip(repo, branch):
    if not branch or branch.startswith("-") or branch.startswith("refs/"):
        raise ValueError("use short local branch names")
    full = "refs/heads/" + branch
    git(repo, "check-ref-format", full)
    return git(repo, "rev-parse", "--verify", "--end-of-options", full + "^{commit}").decode("ascii").strip()


def parents(repo, sha):
    return git(repo, "rev-list", "--parents", "-n", "1", sha).decode("ascii").split()[1:]


def paths(repo, sha):
    lineage = parents(repo, sha)
    options = ("--no-commit-id", "--name-only", "--no-renames", "-r", "-z")
    comparison = (lineage[0], sha) if lineage else ("--root", sha)
    raw = git(repo, "diff-tree", *options, *comparison, "--")
    return sorted(x.decode("utf-8") for x in raw.split(b"\0") if x)


def assemble(repo, since, candidates=(), limit=100):
    if re.fullmatch(r"[0-9a-f]{40}", since) is None or not 1 <= limit <= 500:
        raise ValueError("full baseline SHA and limit 1–500 required")
    if git(repo, "rev-parse", "--is-shallow-repository").strip() != b"false":
        raise ValueError("shallow history cannot support complete evidence")
    master = branch_tip(repo, "master")
    if not git(repo, "merge-base", "--is-ancestor", since, master, ancestry=True):
        raise ValueError("baseline is not an ancestor of master")
    commits = git(repo, "rev-list", "--first-parent", f"--max-count={limit + 1}",
                  f"{since}..{master}").decode("ascii").split()
    if len(commits) > limit:
        raise ValueError("history window exceeds the explicit limit")
    if commits and parents(repo, commits[-1])[:1] != [since]:
        raise ValueError("baseline must be on the first-parent chain")
    rows = [{"ref": "master", "sha": sha, "paths": paths(repo, sha)} for sha in commits]
    integrated = []
    for branch in sorted(set(candidates) - {"master"}):
        sha = branch_tip(repo, branch)
        if git(repo, "merge-base", "--is-ancestor", sha, master, ancestry=True):
            integrated.append({"ref": branch, "sha": sha})
        else:
            rows.append({"ref": branch, "sha": sha, "paths": paths(repo, sha)})
    result = summarize(rows)
    result.update(master_sha=master, baseline_sha=since, canonical_commits_observed=len(commits),
                  candidate_heads_already_reachable=integrated, source="LOCAL_PINNED_REFS_ONLY")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--since", required=True)
    parser.add_argument("--candidate", action="append", default=[])
    parser.add_argument("--limit", type=int, default=100)
    args = parser.parse_args()
    try:
        result = assemble(args.repo, args.since, args.candidate, args.limit)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=True, sort_keys=True))


if __name__ == "__main__":
    main()
