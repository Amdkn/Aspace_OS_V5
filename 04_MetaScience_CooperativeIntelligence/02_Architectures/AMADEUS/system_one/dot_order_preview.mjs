import { createHash } from 'node:crypto';
import assert from 'node:assert/strict';
const verbs = new Set(['CONTINUE','REPAIR','VERIFY','WAIT','ESCALATE','STOP']);
const validId = x => typeof x === 'string' && /^[a-zA-Z0-9_.:-]{1,100}$/.test(x);
const hex = x => typeof x === 'string' && /^[a-f0-9]{64}$/.test(x);
const hash = x => createHash('sha256').update(JSON.stringify(x)).digest('hex');
// A neural policy may propose a verb. This deterministic gate never invents one,
// never grants authority, and never sends to Dot.
export function compileOrder(state, proposal, journal = new Set()) {
  const block = reason => ({status:'NO_DISPATCH',reason});
  if (!state || !validId(state.missionId) || !validId(state.version) ||
      !hex(state.receiptSha) || !validId(state.nextStepId) ||
      !Array.isArray(state.allowedVerbs) || !state.allowedVerbs.every(x=>verbs.has(x)) ||
      !Number.isSafeInteger(state.remainingTurns) || state.remainingTurns<0)
    return block('INVALID_OR_INCOMPLETE_OBSERVATION');
  if (state.receiptVerified !== true || state.mandateActive !== true)
    return block('UNVERIFIED_RECEIPT_OR_MANDATE');
  if (!proposal || !verbs.has(proposal.verb) || proposal.version !== state.version)
    return block('INVALID_OR_STALE_PROPOSAL');
  if (state.inFlight !== false) return block('IN_FLIGHT_OR_UNKNOWN');
  if (state.humanRequired !== false) return block('HUMAN_REQUIRED_OR_UNKNOWN');
  if (state.remainingTurns===0) return block('BUDGET_EXHAUSTED');
  if (['WAIT','STOP','ESCALATE'].includes(proposal.verb)) return block(proposal.verb);
  if (!state.allowedVerbs.includes(proposal.verb)) return block('NOT_AUTHORIZED');
  if (state.phase!=='READY') return block('NOT_READY');
  const requestId=hash(['amadeus.dot.order.v1',state.missionId,state.version,state.receiptSha,state.nextStepId,proposal.verb]);
  if(journal.has(requestId))return block('DUPLICATE_OR_UNCERTAIN_SEND');
  return {status:'PREVIEW_ONLY',schema:'amadeus.dot.order.v1',requestId,missionId:state.missionId,expectedVersion:state.version,receiptSha:state.receiptSha,stepId:state.nextStepId,verb:proposal.verb,
    text:'Mandat '+state.missionId+' — '+proposal.verb+' '+state.nextStepId+'. Revalide la version '+state.version+' et le reçu '+state.receiptSha+' avant toute action. RequestId '+requestId+'. Reste dans le mandat; ne rejoue pas les effets déjà produits. Livre preuve, résultat et prochain checkpoint. Stoppe si autorité ou budget insuffisants.'};
}
export function selfTest() {
 const s={missionId:'AMD-WP02',version:'v1',receiptSha:'a'.repeat(64),nextStepId:'WP02-S1B',allowedVerbs:['CONTINUE','VERIFY'],remainingTurns:1,receiptVerified:true,mandateActive:true,inFlight:false,humanRequired:false,phase:'READY'};
 const p={verb:'CONTINUE',version:'v1'}, a=compileOrder(s,p);
 assert.equal(a.status,'PREVIEW_ONLY');
 assert.equal(a.requestId,compileOrder(s,p).requestId);
 assert.equal(compileOrder(s,p,new Set([a.requestId])).reason,'DUPLICATE_OR_UNCERTAIN_SEND');
 assert.equal(compileOrder(s,{...p,version:'v0'}).reason,'INVALID_OR_STALE_PROPOSAL');
 assert.equal(compileOrder({...s,receiptVerified:false},p).reason,'UNVERIFIED_RECEIPT_OR_MANDATE');
 assert.equal(compileOrder({...s,inFlight:true},p).reason,'IN_FLIGHT_OR_UNKNOWN');
 assert.equal(compileOrder({...s,humanRequired:true},p).reason,'HUMAN_REQUIRED_OR_UNKNOWN');
 assert.equal(compileOrder({...s,remainingTurns:0},p).reason,'BUDGET_EXHAUSTED');
 assert.equal(compileOrder(s,{...p,verb:'REPAIR'}).reason,'NOT_AUTHORIZED');
 assert.equal(compileOrder(s,{...p,verb:'WAIT'}).reason,'WAIT');
 assert.equal(compileOrder({...s,phase:'DONE'},p).reason,'NOT_READY');
 assert.equal(compileOrder({...s,receiptSha:null},p).reason,'INVALID_OR_INCOMPLETE_OBSERVATION');
 assert.equal(compileOrder({...s,inFlight:undefined},p).reason,'IN_FLIGHT_OR_UNKNOWN');
 assert.equal(compileOrder(s,null).reason,'INVALID_OR_STALE_PROPOSAL');
 return {status:'PASS',assertions:14,transport:'NONE',neuralInference:'NONE',example:a};
}
if(process.argv.includes('--self-test'))console.log(JSON.stringify(selfTest()));
