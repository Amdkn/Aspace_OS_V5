// AMD-S06 reference metric instrument; no model inference, no external calls.
export function evaluate(rows,bins=10,threshold=0){
 if(!Array.isArray(rows)||!rows.length||!Number.isInteger(bins)||bins<1||!Number.isFinite(threshold)||threshold<0||threshold>1)throw Error("invalid evaluation input");
 const groups=Array.from({length:bins},()=>({n:0,confidence:0,correct:0}));
 let brier=0,nll=0,correct=0,accepted=0,errors=0;
 for(const r of rows){
  const p=r.probabilities;
  if(!Array.isArray(p)||p.length<2||!Number.isInteger(r.target)||r.target<0||r.target>=p.length||p.some(x=>!Number.isFinite(x)||x<0||x>1)||Math.abs(p.reduce((a,b)=>a+b,0)-1)>1e-8)throw Error("invalid probability row");
  const conf=Math.max(...p),pred=p.indexOf(conf),ok=Number(pred===r.target);
  const g=groups[Math.min(bins-1,Math.floor(conf*bins))];g.n++;g.confidence+=conf;g.correct+=ok;
  brier+=p.reduce((sum,v,i)=>sum+(v-Number(i===r.target))**2,0);nll-=Math.log(Math.max(p[r.target],1e-15));correct+=ok;
  if(conf>=threshold){accepted++;errors+=1-ok;}
 }
 const n=rows.length;
 return {n,accuracy:correct/n,brier:brier/n,nll:nll/n,ece:groups.reduce((s,g)=>s+(g.n?Math.abs(g.confidence-g.correct)/n:0),0),coverage:accepted/n,selectiveRisk:accepted?errors/accepted:null,bins:groups};
}
export function selfTest(){
 const near=(a,b)=>{if(Math.abs(a-b)>1e-10)throw Error(`${a} != ${b}`)};
 const rows=[{probabilities:[.8,.2],target:0},{probabilities:[.6,.4],target:1}];
 let r=evaluate(rows,10,.7);near(r.accuracy,.5);near(r.brier,.4);near(r.ece,.4);near(r.coverage,.5);near(r.selectiveRisk,0);near(r.nll,-Math.log(.32)/2);
 r=evaluate([{probabilities:[1,0],target:0}]);near(r.accuracy,1);near(r.brier,0);near(r.ece,0);
 r=evaluate(rows,10,1);near(r.coverage,0);if(r.selectiveRisk!==null)throw Error("empty coverage");
 let rejected=0;for(const p of [[.8,.8],[NaN,0],[-.2,1.2]]){try{evaluate([{probabilities:p,target:0}])}catch{rejected++}}if(rejected!==3)throw Error("invalid rows accepted");
 return {status:"PASS",assertions:12,invalidRowsRejected:3,scope:"synthetic metric fixtures only"};
}
if (typeof process !== "undefined" && process.argv.includes("--self-test")) console.log(JSON.stringify(selfTest()));
