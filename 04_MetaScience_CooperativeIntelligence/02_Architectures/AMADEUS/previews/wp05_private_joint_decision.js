/* WP05: selective disclosure CPU-only fixture. Run: node wp05_private_joint_decision.js
 * Neither proposal nor reply grants authority. There is no execution adapter.
 * "Bits" count ideal payload, not framed wire bytes. Identity/timing are not hidden.
 */
"use strict";

function boundedInt(n, bound) {
  if (!Number.isInteger(n) || n < 0 || n >= bound) throw new RangeError("outside schema");
  return n;
}

function queryA(index, n) {
  return boundedInt(index, n);
}

function replyB(query, privateMask, n) {
  boundedInt(query, n);
  boundedInt(privateMask, 2 ** n);
  return (privateMask >>> query) & 1;
}

function completeA(index, reply, n) {
  boundedInt(index, n);
  boundedInt(reply, 2);
  return reply === 1 ? index : null; // Typed proposal OR abstain, nothing binds.
}

function oracle(candidate, mask, n) {
  const policy = mask.toString(2).padStart(n, "0").split("").reverse();
  return policy[candidate] === "1" ? candidate : null;
}

function benchmark(n) {
  if (![2, 4, 8, 16].includes(n)) throw new RangeError("unsupported test width");
  const halfDuplexBudget = Math.log2(n) + 1;
  // Fixed fair one-way comparator: reveal the first b policy entries, abstain elsewhere.
  // Not an optimum classifier. The exact lower bound is established separately below.
  const truncated = (1 << halfDuplexBudget) - 1;
  let total = 0, matches = 0, permitted = 0, unsafe = 0, oneWayMatch = 0;
  let zeroAcceptance = 0, differentB = 0, differentA = 0;
  const disclosureBins = Array.from({ length: n }, () => [0, 0]);
  for (let a = 0; a < n; ++a) {
    const query = queryA(a, n);
    for (let mask = 0; mask < 2 ** n; ++mask) {
      const answer = replyB(query, mask, n);
      disclosureBins[a][answer]++;
      const chosen = completeA(a, answer, n);
      const expected = oracle(a, mask, n);
      const oneway = a < halfDuplexBudget && ((mask & truncated) >>> a & 1) ? a : null;
      total++;
      matches += Number(chosen === expected);
      permitted += Number(expected !== null);
      unsafe += Number(chosen !== null && chosen !== expected);
      oneWayMatch += Number(oneway === expected);
      zeroAcceptance += Number(null === expected);
      differentB += Number(oracle(a, mask ^ (1 << a), n) !== expected);
      differentA += Number((oracle(a, mask, n) !== null) !== (oracle((a+1)%n, mask, n) !== null));
    }
  }
  if (matches !== total || unsafe || differentB !== total || differentA !== total / 2)
    throw Error("joint-decision invariant failed");
  if (!disclosureBins.every(b => b[0] === 2 ** (n-1) && b[1] === 2 ** (n-1)))
    throw Error("reply leaks additional policy information in uniform enumeration");
  return {
    options: n, distinct_joint_states: total, oracle_matches: matches,
    permits: permitted, forbidden_proposals: unsafe,
    baseline_no_exchange_safe_abstain_correct: zeroAcceptance,
    baseline_fixed_prefix_same_budget_correct: oneWayMatch,
    both_private_inputs_necessary: { changing_policy_flips: differentB, changing_candidate_flips: differentA },
    whole_policy_bits: n,
    interactive_bits: { candidate: halfDuplexBudget - 1, policy_reply: 1, total: halfDuplexBudget },
    exact_fixed_length_one_way_B_to_A_lower_bound_bits: n,
    consistent_B_policies_for_A_after_reply: disclosureBins[0][0],
  };
}

function run() {
  // If two distinct masks share a B->A message, they differ at some index.
  // Give A that candidate: same message, opposite required answers. Thus every
  // exact fixed-length one-way encoding independent of the private query needs
  // >= 2^n different codewords, i.e. n bits. This does not bound lossy protocols.
  const invalid = [
    () => queryA(8,8), () => queryA("1",8), () => replyB(-1,0,8),
    () => replyB(0,256,8), () => completeA(0,2,8), () => completeA(0,null,8),
  ];
  for (const call of invalid) {
    let ok = false;
    try { call(); } catch (e) { ok = e instanceof RangeError; }
    if (!ok) throw Error("invalid typed message accepted");
  }
  return {
    experiment: "WP05-PRIVATE-JOINT-DECISION/v1",
    invalid_messages_rejected: invalid.length,
    cases: [2,4,8,16].map(benchmark),
    scope: "Synthetic one-candidate decision; no confidentiality guarantee or live effect.",
    stats_note: "The query reveals A's candidate; B reveals the bit for that candidate; repeated distinct queries may reconstruct B's full policy. This is a payload comparison, not measured transport or a latent benchmark.",
    runtime_dispatches: 0,
  };
}

if (typeof module !== "undefined" && require.main === module)
  process.stdout.write(JSON.stringify(run(),null,2)+"\n");
