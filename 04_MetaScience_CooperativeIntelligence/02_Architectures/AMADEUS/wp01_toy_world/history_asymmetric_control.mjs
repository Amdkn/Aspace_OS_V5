// WP01 analytical control. Input: pinned comparable simulated action costs.
// Counts are exact candidate-population counts, not learned rates or new episodes.
export function score(reference, matrix, acquisition = 0) {
  const counts = ["earlyAsEarly", "earlyAsLate", "lateAsEarly", "lateAsLate"];
  if (!counts.every(k => Number.isSafeInteger(matrix[k]) && matrix[k] >= 0) ||
      !Number.isFinite(acquisition) || acquisition < 0) throw new RangeError("invalid costs or counts");
  const n = counts.reduce((s,k)=>s+matrix[k],0);
  const worlds = reference.worlds;
  if (!n || !Number.isSafeInteger(n) || !Number.isSafeInteger(worlds) || worlds <= 0 || worlds % 2) {
    throw new RangeError("requires a nonempty target population and matched source conditions");
  }
  const cost = reference.total_cost_by_condition;
  const actions = Object.keys(cost.early).sort();
  if (!actions.length || !actions.every(a => Number.isSafeInteger(cost.early[a]) && Number.isSafeInteger(cost.late[a]))) {
    throw new TypeError("inconsistent action costs");
  }
  const best = (e,l) => actions.map(a=>({action:a,objective:e*cost.early[a]+l*cost.late[a]}))
    .reduce((a,b)=>a.objective<=b.objective?a:b);
  const early = best(matrix.earlyAsEarly,matrix.lateAsEarly);
  const late = best(matrix.earlyAsLate,matrix.lateAsLate);
  const fixed = best(matrix.earlyAsEarly+matrix.earlyAsLate,matrix.lateAsEarly+matrix.lateAsLate);
  const divisor = n * (worlds / 2);
  const gross = (fixed.objective-early.objective-late.objective)/divisor;
  return {
    accuracy: (matrix.earlyAsEarly+matrix.lateAsLate)/n,
    priorLate: (matrix.lateAsEarly+matrix.lateAsLate)/n,
    fixed: fixed.action, early: early.action, late: late.action,
    gross, net: gross-acquisition, acquireCue: gross>acquisition,
  };
}

export function runCases(reference) {
  const optimistic = {earlyAsEarly:30,earlyAsLate:20,lateAsEarly:0,lateAsLate:50};
  const selective = {earlyAsEarly:50,earlyAsLate:0,lateAsEarly:20,lateAsLate:30};
  const symmetric90 = {earlyAsEarly:45,earlyAsLate:5,lateAsEarly:5,lateAsLate:45};
  const results = {optimistic: score(reference,optimistic), selective: score(reference,selective),
      symmetric90: score(reference,symmetric90), priced: score(reference,selective,0.3)};
  if (results.optimistic.accuracy!==0.8 || results.selective.accuracy!==0.8 ||
      results.optimistic.gross!==0 || results.selective.gross!==0.3 ||
      results.symmetric90.gross!==0.3 || results.priced.acquireCue) throw new Error("pinned control changed");
  return results;
}
