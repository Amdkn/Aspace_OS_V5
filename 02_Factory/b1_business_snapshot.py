"""Local B1 snapshot from one explicitly selected business and its B2 reports.

JSON stdin → JSON stdout. Expected keys: business_id, domains (8 objects
with id/label), reports (objects with business_id, domain_id, state and
optional evidence, decision, depends_on and sprint {id, rock_id}). Optional
charters carry draft source references separately from delivery reports. An
optional rock {id, title} selects the B1 mandate to reconcile. This projection does not verify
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


def dependency_view(rows):
    """Surface declared dependencies without turning missing reports into facts."""
    by_id = {row["id"]: row for row in rows}
    edges = {key: set(row["depends_on"]) for key, row in by_id.items()}
    reachable = {}
    for key, targets in edges.items():
        seen, queue = set(), list(targets)
        while queue:
            node = queue.pop()
            if node not in seen:
                seen.add(node)
                queue.extend(edges[node])
        reachable[key] = seen

    cycles = set()
    for key, targets in reachable.items():
        if key in targets:
            cycles.add(tuple(sorted(node for node in targets if key in reachable[node])))

    reported_blocked = [key for key, row in by_id.items() if row["state"] == "blocked"]
    unreported = [key for key, row in by_id.items() if row["state"] == "unreported"]
    impact = []
    for key in sorted(by_id):
        blocked = sorted(reachable[key].intersection(reported_blocked) - {key})
        missing = sorted(reachable[key].intersection(unreported))
        if blocked or missing:
            impact.append({"domain_id": key, "reported_blocked_prerequisites": blocked,
                           "unreported_prerequisites": missing})
    return {"basis": "declared_b2_reports_only", "reported_blocked_domains": sorted(reported_blocked),
            "cycle_groups": [list(group) for group in sorted(cycles)], "dependency_exposure": impact}


def arbitration_view(rows, dependency):
    """Invert declared exposure for B1; missing data is not a blocker."""
    labels = {row["id"]: row["label"] for row in rows}
    reported = {domain: set() for domain in dependency["reported_blocked_domains"]}
    missing = {}
    for row in dependency["dependency_exposure"]:
        domain = row["domain_id"]
        for prerequisite in row["reported_blocked_prerequisites"]:
            reported[prerequisite].add(domain)
        for prerequisite in row["unreported_prerequisites"]:
            missing.setdefault(prerequisite, set()).add(domain)

    def describe(groups):
        return [
            {"domain_id": domain, "label": labels[domain],
             "dependent_domain_ids": sorted(groups[domain]),
             "dependent_count": len(groups[domain])}
            for domain in sorted(groups, key=lambda key: (-len(groups[key]), key))
        ]

    return {"basis": "declared_b2_reports_only",
            "order": "dependent_count_desc_then_domain_id",
            "reported_blocker_reach": describe(reported),
            "missing_report_reach": describe(missing)}


def rock_alignment(rock, rows, sprints):
    """Keep visibility on all domains without crediting an outdated sprint."""
    return {
        "rock": rock,
        "domains": [
            {
                "domain_id": row["id"],
                "sprint": sprints.get(row["id"]),
                "alignment": (
                    "unreported" if row["state"] == "unreported"
                    else "unlinked" if row["id"] not in sprints
                    else "linked" if sprints[row["id"]]["rock_id"] == rock["id"]
                    else "different_rock"
                ),
            }
            for row in rows
        ],
    }


def draft_charter_view(business, domains, entries):
    """Keep design sources visible without making staff or delivery claims."""
    if not isinstance(entries, list) or len(entries) > len(domains):
        raise ValueError("charters must be a bounded list")
    indexed = {}
    for entry in entries:
        if not isinstance(entry, dict) or entry.get("business_id") != business:
            raise ValueError("charter from another business")
        domain = ident(entry.get("domain_id"), "charter domain_id")
        if domain not in domains or domain in indexed or entry.get("status") != "draft":
            raise ValueError("unknown, duplicate or non-draft charter")
        indexed[domain] = ident(entry.get("source_ref"), "charter source_ref")
    return {
        "basis": "declared_draft_charters_only",
        "source_verified_by_snapshot": False,
        "draft_count": len(indexed),
        "domains": [{
            "domain_id": domain,
            "status": "draft" if domain in indexed else "not_supplied",
            "source_ref": indexed.get(domain),
        } for domain in domains],
    }


def build(payload):
    business = ident(payload["business_id"], "business_id")
    domains = payload["domains"]
    reports = payload["reports"]
    if not isinstance(domains, list) or len(domains) != 8 or not isinstance(reports, list):
        raise ValueError("expected eight business domains and a list of reports")
    rock = payload.get("rock")
    if rock is not None:
        rock = {key: ident(rock[key], f"rock {key}") for key in ("id", "title")}
    by_domain = {}
    sprints = {}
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
        sprint = report.get("sprint")
        if sprint is not None:
            if rock is None:
                raise ValueError("sprint requires an explicit B1 rock")
            sprints[domain] = {key: ident(sprint[key], f"sprint {key}")
                               for key in ("id", "rock_id")}
        by_domain[domain].update(state=state, depends_on=sorted(deps), **updates)
    rows = list(by_domain.values())
    dependency = dependency_view(rows)
    result = {
        "business_id": business, "mode": "snapshot_only", "domains": rows,
        "reported_count": len(reports),
        "dependency_view": dependency,
        "b1_arbitration": arbitration_view(rows, dependency),
        "missing_reports": [r["id"] for r in rows if r["state"] == "unreported"],
        "decisions_for_b1": [{"domain_id": r["id"], "decision": r["decision"]}
                            for r in rows if r["decision"] is not None],
    }

    if rock is not None:
        result["rock_alignment"] = rock_alignment(rock, rows, sprints)
    if "charters" in payload:
        result["charter_view"] = draft_charter_view(business, by_domain, payload["charters"])
    return result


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
