"""Local B1 snapshot from one explicitly selected business and its B2 reports.

JSON stdin → JSON stdout. Expected keys: business_id, domains (8 objects
with id/label), reports (objects with business_id, domain_id, state and
optional evidence, decision, depends_on). This projection does not verify
evidence URLs, mutate source records, or claim a live integration.
"""
import argparse
import json
import re
import sys
from pathlib import Path

STATES = {"planned", "active", "blocked", "reported_done"}


def ident(value, label):
    if not isinstance(value, str) or not value or value.strip() != value:
        raise ValueError(f"{label}: expected nonempty trimmed text")
    return value


def build(payload):
    business = ident(payload["business_id"], "business_id")
    domains = payload["domains"]
    reports = payload["reports"]
    if not isinstance(domains, list) or len(domains) != 8 or not isinstance(reports, list):
        raise ValueError("expected eight business domains and a list of reports")
    by_domain = {}
    for entry in domains:
        domain = ident(entry["id"], "domain id")
        if domain in by_domain:
            raise ValueError(f"duplicate domain: {domain}")
        by_domain[domain] = {
            "id": domain, "label": ident(entry["label"], "domain label"),
            "state": "unreported", "evidence": None, "decision": None, "depends_on": [],
        }
    for report in reports:
        if report["business_id"] != business:
            raise ValueError("report from another business")
        domain = ident(report["domain_id"], "report domain_id")
        if domain not in by_domain or by_domain[domain]["state"] != "unreported":
            raise ValueError(f"unknown or duplicate report: {domain}")
        state = ident(report["state"], "report state")
        if state not in STATES:
            raise ValueError(f"unknown report state: {state}")
        deps = report.get("depends_on", [])
        if not isinstance(deps, list):
            raise ValueError("depends_on must be a list")
        deps = [ident(dep, "dependency") for dep in deps]
        if len(deps) != len(set(deps)) or any(
            dep == domain or dep not in by_domain for dep in deps
        ):
            raise ValueError(f"invalid dependencies: {domain}")
        updates = {key: (ident(report[key], key) if report.get(key) is not None else None)
                   for key in ("evidence", "decision")}
        by_domain[domain].update(state=state, depends_on=sorted(deps), **updates)
    rows = list(by_domain.values())
    return {
        "business_id": business, "mode": "snapshot_only", "domains": rows,
        "reported_count": len(reports),
        "missing_reports": [r["id"] for r in rows if r["state"] == "unreported"],
        "decisions_for_b1": [{"domain_id": r["id"], "decision": r["decision"]}
                            for r in rows if r["decision"] is not None],
    }


def ld01_roles(markdown):
    """Decode the existing LD01 governance role list, not a tenant taxonomy."""
    entries = re.findall(r"^- `(B2\.([1-8])_([A-Za-z][A-Za-z0-9_]*))`(?:\s|$)",
                         markdown, flags=re.MULTILINE)
    if [number for _, number, _ in entries] != list("12345678"):
        raise ValueError("expected ordered LD01 roles B2.1 through B2.8")
    return [{"id": role, "label": label.replace("_", " ")}
            for role, _, label in entries]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ld01-role-catalog", type=Path,
                        help="LD01 B2 playbook README; stdin is a list of LD01-governance reports")
    args = parser.parse_args()
    try:
        data = json.load(sys.stdin)
        if args.ld01_role_catalog:
            domains = ld01_roles(args.ld01_role_catalog.read_text(encoding="utf-8"))
            data = {"business_id": "LD01-governance", "domains": domains, "reports": data}
        snapshot = build(data)
        if args.ld01_role_catalog:
            snapshot["mode"] = "ld01_governance_role_snapshot"
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"Invalid B1 input: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(snapshot, ensure_ascii=True, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
