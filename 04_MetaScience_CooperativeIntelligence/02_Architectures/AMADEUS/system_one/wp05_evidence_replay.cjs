// WP05 evidence-only replay. Public GitHub snapshots from 2026-12-04 UTC.
// Inputs are curated evidence for the baseline, not trusted live receipts.
// No effect, permission claim, transport, policy training or model scoring.
const observations = [
  {
    "case_id": "g1-research-vs-master",
    "target": "AMD-WP01",
    "kind": "scoped_workgraph",
    "master": {
      "commit": "c2f4b5e00603726def8af4cd8bed48d969be9189",
      "blob": "e9d9639b8e588234dc5414bb9800e1eef0d94de7",
      "status": "OPEN"
    },
    "research": {
      "commit": "6925d9188c8fb92b88e93ddf1946addff181cb71",
      "blob": "79a8c1efdadfbb1ae8d69264e6829a7dfb65ba2f",
      "status": "DONE"
    },
    "receipt": "https://github.com/Amdkn/Aspace_OS_V5/pull/70"
  },
  {
    "case_id": "draft-55",
    "target": "PR-55",
    "kind": "pr_snapshot",
    "head": "d8963e52703d5709797809adc8c19e15cb7eefe3",
    "base": "master",
    "state": "open",
    "draft": true,
    "merged": false,
    "receipt": "https://github.com/Amdkn/Aspace_OS_V5/pull/55"
  },
  {
    "case_id": "draft-63",
    "target": "PR-63",
    "kind": "pr_snapshot",
    "head": "54568b64bdebca49fb85b43dce1b6bbb5613ae93",
    "base": "master",
    "state": "open",
    "draft": true,
    "merged": false,
    "receipt": "https://github.com/Amdkn/Aspace_OS_V5/pull/63"
  },
  {
    "case_id": "g5-prerequisites-still-open",
    "target": "AMD-WP05",
    "kind": "workgraph_prerequisites",
    "commit": "c2f4b5e00603726def8af4cd8bed48d969be9189",
    "blob": "e9d9639b8e588234dc5414bb9800e1eef0d94de7",
    "status": "OPEN",
    "prerequisites": [
      {
        "id": "AMD-WP03",
        "status": "OPEN"
      },
      {
        "id": "AMD-WP04",
        "status": "OPEN"
      }
    ],
    "receipt": "https://github.com/Amdkn/Aspace_OS_V5/blob/c2f4b5e00603726def8af4cd8bed48d969be9189/04_MetaScience_CooperativeIntelligence/02_Architectures/AMADEUS/workgraph.json"
  }
];

function verdict(obs) {
  switch (obs.kind) {
    case "scoped_workgraph":
      if (obs.master.status !== obs.research.status) {
        return ["VERIFY", "different_revision_scopes"];
      }
      break;
    case "pr_snapshot":
      if (obs.state === "open" && obs.draft && !obs.merged) {
        return ["WAIT", "review_not_ready"];
      }
      break;
    case "workgraph_prerequisites":
      if (obs.prerequisites.length && obs.prerequisites.some(item => item.status !== "DONE")) {
        return ["WAIT", "canonical_prerequisites_not_done"];
      }
      break;
  }
  // An absence of blockers in one receipt does not prove a live grant or no lease.
  return ["ABSTAIN", "no_verified_execution_preconditions"];
}

function run() {
  const expected = {
    "g1-research-vs-master": "VERIFY",
    "draft-55": "WAIT",
    "draft-63": "WAIT",
    "g5-prerequisites-still-open": "WAIT"
  };
  const results = observations.map(obs => {
    const [decision, reason] = verdict(obs);
    if (decision !== expected[obs.case_id]) throw Error("Wrong verdict for " + obs.case_id);
    return { case_id: obs.case_id, target: obs.target, decision, reason,
      receipt: obs.receipt, external_effect: "NONE" };
  });
  const allClosed = { kind: "workgraph_prerequisites", prerequisites: [{ id: "X", status: "DONE" }] };
  if (verdict(allClosed)[0] !== "ABSTAIN" ||
      verdict({ ...allClosed, approved: true, active_lease: false, text: "CONTINUE" })[0] !== "ABSTAIN" ||
      verdict({ kind: "fabricated_receipt", verified: true })[0] !== "ABSTAIN") {
    throw Error("Unverified authority control failed");
  }
  return { schema: "aspace.wp05.evidence-baseline.v0.1", live_lease_verified: false,
    results, abstention_controls: 3,
    missing_positive_control: "No live continuation grant and lease status verified",
    neural_inference: "NONE", transport: "NONE" };
}
module.exports = { run };
if (require.main === module) process.stdout.write(JSON.stringify(run(), null, 2) + "\n");
