"""Local B1 snapshot from one explicitly selected business and its B2 reports.

JSON stdin → JSON stdout. Expected keys: business_id, domains (8 objects
with id/label), reports (objects with business_id, domain_id, state and
optional evidence, decision, depends_on). This projection does not verify
evidence URLs, mutate source records, or claim a live integration.
"""
import json
import sys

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


def main():
    try:
        snapshot = build(json.load(sys.stdin))
    except (ValueError, KeyError, TypeError) as exc:
        print(f"Invalid B1 input: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(snapshot, ensure_ascii=True, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
