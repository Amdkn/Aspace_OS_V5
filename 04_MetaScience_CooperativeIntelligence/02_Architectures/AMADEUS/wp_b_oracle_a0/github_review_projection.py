"""Project nominated V5 pull requests into the offline weekly allocator.

Inputs: a GitHub PR metadata snapshot and a separate, explicit review mandate.
No scraping, priority inference, workflow calls, task dispatch, or Oracle data.
updated_at measures metadata recency, not proof that work was executed.
"""
import argparse
import datetime as dt
import json
from pathlib import Path
import re

from weekly_allocation import DOMAINS, OPERATING_SYSTEMS, allocate_week

REPOSITORY = "Amdkn/Aspace_OS_V5"


def _timestamp(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value
    ):
        raise ValueError("expected a UTC GitHub timestamp")
    return dt.datetime.fromisoformat(value[:-1] + "+00:00")


def _positive(value, field):
    if type(value) is not int or value < 1:
        raise ValueError(f"{field} must be a positive integer")
    return value


def project(snapshot, mandate):
    capture = _timestamp(snapshot["captured_at"])
    observations = {}
    for row in snapshot["pulls"]:
        if row["base"]["repo"]["full_name"] != REPOSITORY:
            raise ValueError("snapshot contains another repository")
        number = _positive(row["number"], "pull number")
        if number in observations:
            raise ValueError("duplicate PR observation")
        updated = _timestamp(row["updated_at"])
        if updated > capture:
            raise ValueError("PR metadata is newer than capture")
        sha = row["head"]["sha"]
        if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}", sha):
            raise ValueError("expected immutable GitHub head")
        if row["state"] not in ("open", "closed") or type(row["draft"]) is not bool:
            raise ValueError("unknown PR state")
        observations[number] = (row["state"], row["draft"], updated, sha)

    candidates, checks, seen = [], [], set()
    freshness = mandate["freshness_days"]
    if type(freshness) is not int or freshness < 0:
        raise ValueError("freshness_days must be a nonnegative integer")
    for review in mandate["reviews"]:
        number = _positive(review["number"], "nominated pull number")
        if number in seen:
            raise ValueError("duplicate review nomination")
        seen.add(number)
        if review["domain"] not in DOMAINS or review["os"] not in OPERATING_SYSTEMS:
            raise ValueError("unknown nominated domain or OS")
        rank = _positive(review["rank"], "rank")
        minutes = _positive(review["minutes"], "minutes")
        if not isinstance(review["owner_ref"], str) or not review["owner_ref"].strip():
            raise ValueError("review owner must be explicit")
        observed = observations.get(number)
        reason = "missing"
        if observed is not None:
            state, draft, updated, sha = observed
            reason = ("closed" if state == "closed" else "draft" if draft else
                      "stale" if (capture.date() - updated.date()).days > freshness
                      else "eligible")
            if reason == "eligible":
                candidates.append({
                    **{k: review[k] for k in ("domain", "os", "owner_ref")},
                    "candidate_id": f"github-pr-{number}-{sha}",
                    "action": "review_github_pull_request",
                    "rank": rank, "minutes": minutes,
                    "evidence_ref": f"https://github.com/{REPOSITORY}/pull/{number}/commits/{sha}",
                    "observed_on": updated.date().isoformat(),
                })
        checks.append({"number": number, "domain": review["domain"], "reason": reason})
    allocation = allocate_week({
        "as_of": capture.date().isoformat(),
        "capacity_minutes": mandate["capacity_minutes"],
        "freshness_days": freshness, "candidates": candidates,
    })
    return {"schema": "amadeus.github_pr_projection.v1",
            "repository": REPOSITORY, "captured_at": snapshot["captured_at"],
            "review_checks": sorted(checks, key=lambda check: check["number"]),
            "allocation": allocation}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("snapshot", type=Path, help="minimal V5 PR metadata")
    parser.add_argument("mandate", type=Path, help="explicit ranked PR review nominations")
    args = parser.parse_args(argv)
    result = project(json.loads(args.snapshot.read_text("utf-8")),
                     json.loads(args.mandate.read_text("utf-8")))
    print(json.dumps(result, sort_keys=True, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
