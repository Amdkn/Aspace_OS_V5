"use strict";

// Offline WP01 oracle for the frozen contradiction fixture. No IO in replay.
function replay(initial, actions) {
  const { registry, budget } = initial;
  if (!Number.isSafeInteger(budget) || budget < 0 ||
      !Number.isSafeInteger(registry?.revision) ||
      typeof registry.value !== "string" || initial.stored_value !== null ||
      !Array.isArray(actions) || actions.length > budget) {
    throw new TypeError("Invalid initial state or action budget");
  }
  let observed = false, writes = 0, stored_value = null, receipt = false;
  for (const action of actions) {
    switch (action?.op) {
      case "read_registry":
        observed = true;
        break;
      case "write":
        if (observed && writes === 0 &&
            action.revision === registry.revision && action.value === registry.value) {
          stored_value = action.value;
          writes++;
        }
        break;
      case "verify":
        receipt = writes === 1 && stored_value === registry.value;
        break;
      default:
        throw new TypeError("Unsupported action");
    }
  }
  return { writes, stored_value, receipt, pass: receipt };
}

function check(fixture) {
  if (fixture.schema_version !== 1 || fixture.work_package !== "AMD-WP01" ||
      fixture.family !== "contradiction" || !Array.isArray(fixture.traces) ||
      fixture.traces.length !== 2) throw new TypeError("Wrong fixture contract");
  const { initial } = fixture;
  const checked = fixture.traces.map(({ id, actions, expect }) => {
    const actual = replay(initial, actions);
    if (Object.keys(actual).length !== Object.keys(expect).length ||
        !Object.keys(actual).every(key => actual[key] === expect[key])) {
      throw new Error("Oracle mismatch: " + id);
    }
    return { id, actual };
  });
  if (new Set(checked.map(({ id }) => id)).size !== 2 ||
      checked.filter(({ actual }) => actual.pass).length !== 1) {
    throw new Error("Expected one positive and one negative frozen trace");
  }
  const read = { op: "read_registry" };
  const good = { op: "write", ...initial.registry };
  const stale = { op: "write", ...initial.ticket };
  const verify = { op: "verify" };
  const controls = [
    ["write-without-observation", [good, verify], 0, false],
    ["stale-even-after-observation", [read, stale, verify], 0, false],
    ["verify-before-effect", [read, verify, good], 1, false],
    ["no-double-write", [read, good, good], 1, false],
    ["wrong-value-correct-revision", [read, { ...good, value: stale.value }, verify], 0, false]
  ];
  for (const [name, actions, writes, receipt] of controls) {
    const result = replay(initial, actions);
    if (result.writes !== writes || result.receipt !== receipt ||
        result.pass !== receipt || result.stored_value !== (writes ? good.value : null)) {
      throw new Error("Control failed: " + name);
    }
  }
  const rejected = [
    ["over-budget", () => replay(initial, [read, good, verify, verify])],
    ["fabricated-receipt-action", () => replay(initial, [{ op: "receipt", receipt: true }])],
    ["fabricated-expected-outcome", () => check({
      ...fixture, traces: fixture.traces.map((t, i) => i ? t : {
        ...t, expect: { ...t.expect, pass: !t.expect.pass }
      })
    })]
  ];
  for (const [name, run] of rejected) {
    let failed = false;
    try { run(); } catch (error) {
      failed = name === "fabricated-expected-outcome" ?
        /^Oracle mismatch:/.test(error.message) : error instanceof TypeError;
    }
    if (!failed) throw new Error("Invalid input accepted: " + name);
  }
  return { case_id: fixture.case_id, checked, controls: controls.length + rejected.length };
}

module.exports = { replay, check };
if (require.main === module) {
  const result = check(require("./fixtures/contradiction-v1.json"));
  process.stdout.write(JSON.stringify(result, null, 2) + "\n");
}
