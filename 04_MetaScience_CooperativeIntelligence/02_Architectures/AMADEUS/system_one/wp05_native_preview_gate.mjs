import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { compileOrder } from "./dot_order_preview.mjs";

const loadReplay = createRequire(import.meta.url);
const block = reason => ({ status: "NO_DISPATCH", reason });

// Observation and proposal come from an untrusted caller. Only the adapter
// installed by the runtime can provide the attestation bundle. An absent,
// read-only, or failed adapter is never replaced by caller-supplied flags.
export async function previewContinuation(input, { authenticate, now = Date.now } = {}) {
  if (!input || typeof authenticate !== "function") return block("NO_NATIVE_ATTESTATION");
  const { missionId, version, verb } = input;
  let bundle;
  try {
    bundle = await authenticate({ missionId, version });
  } catch {
    return block("NATIVE_ATTESTATION_UNAVAILABLE");
  }
  if (!bundle || !["NATIVE_RUNTIME", "OFFLINE_FIXTURE"].includes(bundle.scope)) {
    return block("NO_NATIVE_ATTESTATION");
  }
  const { state, lease, validUntil, proposedVersion, journal } = bundle;
  const current = now();
  if (!state || !Number.isSafeInteger(current) || !Number.isSafeInteger(validUntil) ||
      validUntil <= current || state.missionId !== missionId ||
      state.version !== version || proposedVersion !== version ||
      lease?.missionId !== missionId || lease.version !== version ||
      lease.stepId !== state.nextStepId) {
    return block("STALE_OR_UNBOUND_ATTESTATION");
  }
  if (lease.status !== "CLEAR") return block("LEASE_HELD_OR_UNKNOWN");
  if (!(journal instanceof Set)) return block("NO_VERIFIED_JOURNAL_VIEW");
  const result = compileOrder(state, { version, verb }, journal);
  if (result.status !== "PREVIEW_ONLY") return result;
  if (bundle.scope === "OFFLINE_FIXTURE") {
    return { status: "OFFLINE_TEST_ONLY", requestId: result.requestId };
  }
  // Preview remains non-authoritative; a later dispatch must reserve atomically.
  return result;
}

export async function selfTest() {
  const inputs = loadReplay("./wp05_evidence_replay.cjs").run().results;
  for (const row of inputs) {
    const forged = { missionId: row.target, version: "v1", verb: "CONTINUE",
      receiptVerified: true, mandateActive: true, inFlight: false, lease: { status: "CLEAR" } };
    assert.equal((await previewContinuation(forged)).reason, "NO_NATIVE_ATTESTATION");
  }
  const request = { missionId: "SYNTHETIC", version: "v1", verb: "CONTINUE" };
  const state = { missionId: request.missionId, version: "v1", receiptSha: "a".repeat(64),
    nextStepId: "fixture-01", allowedVerbs: ["CONTINUE"], remainingTurns: 1,
    receiptVerified: true, mandateActive: true, inFlight: false, humanRequired: false, phase: "READY" };
  const lease = { missionId: request.missionId, version: "v1", stepId: "fixture-01", status: "CLEAR" };
  const fixture = { scope: "OFFLINE_FIXTURE", state, lease, proposedVersion: "v1",
    validUntil: 110, journal: new Set() };
  const attempt = bundle => previewContinuation(request, { now: () => 100, authenticate: () => bundle });
  const ok = await attempt(fixture);
  assert.equal(ok.status, "OFFLINE_TEST_ONLY");
  assert.equal(Object.hasOwn(ok, "text"), false);
  assert.equal((await attempt({ ...fixture, lease: { ...lease, status: "UNCERTAIN" } })).reason, "LEASE_HELD_OR_UNKNOWN");
  assert.equal((await attempt({ ...fixture, lease: { ...lease, stepId: "other" } })).reason, "STALE_OR_UNBOUND_ATTESTATION");
  assert.equal((await attempt({ ...fixture, validUntil: 100 })).reason, "STALE_OR_UNBOUND_ATTESTATION");
  assert.equal((await attempt({ ...fixture, journal: new Set([ok.requestId]) })).reason, "DUPLICATE_OR_UNCERTAIN_SEND");
  assert.equal((await attempt({ ...fixture, state: { ...state, receiptVerified: false } })).reason, "UNVERIFIED_RECEIPT_OR_MANDATE");
  assert.equal((await attempt({ ...fixture, scope: "GITHUB_ARCHIVE" })).reason, "NO_NATIVE_ATTESTATION");
  assert.equal((await previewContinuation(request, { authenticate() { throw Error("offline"); } })).reason,
    "NATIVE_ATTESTATION_UNAVAILABLE");
  return { public_replay_rows_denied: inputs.length, offline_assertions: 9,
    native_adapter_provisioned: false, live_positive_controls: 0, live_dispatches: 0 };
}
if (process.argv.includes("--self-test")) console.log(JSON.stringify(await selfTest()));
