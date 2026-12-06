"""AMADEUS WP-A Factory World -- raw history snapshot (the ONLY networked step).

Collects the real V5 history through `gh api` (GitHub REST only):
  * every pull request (state=all): number, title (truncated), author login,
    created/merged/closed times, draft flag, head/base refs, head SHA,
    changed_files/additions/deletions, and check-run conclusions on the head SHA;
  * the commit history of 00_Memoire/WORKGRAPH-MUSE.md (pulse commits), whose
    subjects carry the AVANCEMENT / SAISINE labels;
  * the local file 00_Memoire/WORKGRAPH-MUSE.md (current pulse lines).

Writes data/raw_snapshot.json (sorted keys, deterministic serialisation).
PR bodies are omitted; no tokens, no e-mail addresses (GitHub logins only).
Usage: python3 snapshot.py [--repo Amdkn/Aspace_OS_V5] [--root <repo checkout>]
"""
import argparse
import datetime as dt
import json
import re
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_ROOT = HERE.parents[3]
PULSE_PATH = "00_Memoire/WORKGRAPH-MUSE.md"
TITLE_MAX = 200
SCHEMA = "amadeus.wp_a.raw_snapshot.v1"

# Pulse classes. SAISINE wins over AVANCEMENT because SAISINE subjects say
# "aucun avancement" ("no advance"); the regexes are case-sensitive on purpose.
RE_SAISINE = re.compile(r"\bSAISINE\b")
RE_AVANCEMENT = re.compile(r"\bAVANCEMENT\b")
# Local file pulse lines: "- **2026-12-06 11:30:30 EST — ..."
RE_FILE_LINE = re.compile(r"^- \*\*(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2}) (EST|EDT) — (.*)$")


def classify_pulse(text):
    if RE_SAISINE.search(text):
        return "SAISINE"
    if RE_AVANCEMENT.search(text):
        return "AVANCEMENT"
    return "other"


def gh(path):
    out = subprocess.run(["gh", "api", "-H", "Accept: application/vnd.github+json", path],
                         check=True, capture_output=True, text=True).stdout
    return json.loads(out)


def gh_pages(path, per_page=100):
    sep = "&" if "?" in path else "?"
    page, rows = 1, []
    while True:
        batch = gh(f"{path}{sep}per_page={per_page}&page={page}")
        rows.extend(batch)
        if len(batch) < per_page:
            return rows
        page += 1


def collect_prs(repo):
    prs = []
    for p in gh_pages(f"repos/{repo}/pulls?state=all&sort=created&direction=asc"):
        detail = gh(f"repos/{repo}/pulls/{p['number']}")
        runs = gh(f"repos/{repo}/commits/{p['head']['sha']}/check-runs?per_page=100")
        conclusions = {}
        for run in runs.get("check_runs", []):
            key = run.get("conclusion") or run.get("status") or "unknown"
            conclusions[key] = conclusions.get(key, 0) + 1
        prs.append({
            "number": p["number"],
            "title": (p.get("title") or "")[:TITLE_MAX],
            "author": (p.get("user") or {}).get("login"),
            "created_at": p["created_at"],
            "merged_at": p.get("merged_at"),
            "closed_at": p.get("closed_at"),
            "draft": bool(p.get("draft")),
            "head_ref": p["head"]["ref"],
            "head_sha": p["head"]["sha"],
            "base_ref": p["base"]["ref"],
            "changed_files": detail.get("changed_files"),
            "additions": detail.get("additions"),
            "deletions": detail.get("deletions"),
            "check_runs_total": runs.get("total_count", 0),
            "check_run_conclusions": dict(sorted(conclusions.items())),
        })
    return sorted(prs, key=lambda r: r["number"])


def collect_pulse_commits(repo):
    rows = []
    for c in gh_pages(f"repos/{repo}/commits?path={PULSE_PATH}"):
        subject = c["commit"]["message"].split("\n", 1)[0][:TITLE_MAX]
        rows.append({"sha": c["sha"], "committed_at": c["commit"]["committer"]["date"],
                     "subject": subject, "class": classify_pulse(subject)})
    return sorted(rows, key=lambda r: (r["committed_at"], r["sha"]))


def collect_pulse_file(root):
    path = root / PULSE_PATH
    lines = []
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        m = RE_FILE_LINE.match(line)
        if not m:
            continue
        offset = 5 if m.group(3) == "EST" else 4
        local = dt.datetime.fromisoformat(f"{m.group(1)}T{m.group(2)}")
        utc = (local + dt.timedelta(hours=offset)).strftime("%Y-%m-%dT%H:%M:%SZ")
        lines.append({"line_no": i, "timestamp": utc, "class": classify_pulse(m.group(4))})
    blob = subprocess.run(["git", "-C", str(root), "hash-object", PULSE_PATH],
                          check=True, capture_output=True, text=True).stdout.strip()
    return {"path": PULSE_PATH, "git_blob_sha": blob, "dated_lines": lines}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default="Amdkn/Aspace_OS_V5")
    ap.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    ap.add_argument("--out", type=Path, default=HERE / "data" / "raw_snapshot.json")
    args = ap.parse_args()
    snapshot_time = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    source_sha = gh(f"repos/{args.repo}/commits/master")["sha"]
    local_sha = subprocess.run(["git", "-C", str(args.root), "rev-parse", "HEAD"],
                               check=True, capture_output=True, text=True).stdout.strip()
    snap = {
        "schema": SCHEMA,
        "repo": args.repo,
        "snapshot_time": snapshot_time,
        "source_sha": source_sha,
        "local_checkout_sha": local_sha,
        "privacy": "PR bodies omitted; titles truncated to 200 chars; GitHub logins only, no e-mails or tokens",
        "pull_requests": collect_prs(args.repo),
        "pulse_commits": collect_pulse_commits(args.repo),
        "pulse_file": collect_pulse_file(args.root),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(snap, sort_keys=True, indent=1, ensure_ascii=False) + "\n",
                        encoding="utf-8")
    print(json.dumps({"out": str(args.out), "prs": len(snap["pull_requests"]),
                      "pulse_commits": len(snap["pulse_commits"]),
                      "pulse_file_lines": len(snap["pulse_file"]["dated_lines"]),
                      "source_sha": source_sha, "snapshot_time": snapshot_time}))


if __name__ == "__main__":
    main()
