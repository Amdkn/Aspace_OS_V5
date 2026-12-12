"""Held-out structural positive/negative controls. No learning or model inference."""
import json
from collections import defaultdict
from toy_world import ToyWorld, _task, oracle_policy, state_hash

# Fixed ahead of scoring; each is a DAG that the historical chain generator cannot emit.
SHAPES = {
    "diamond": [[],[0],[0],[1,2],[3]],
    "parallel_roots": [[],[],[0,1],[2], [2,3]],
    "layered_join": [[],[0],[0],[1,2],[1,2],[3,4]],
}
ACTIONS = {
    "inspect":{"name":"test","task":"t0"},
    "reassign":{"name":"reassign","task":"t0","service":"svc_b"},
    "repair":{"name":"repair","task":"t0"},
    "wait":{"name":"wait"},
}
FROZEN_HISTORY = {"early":"inspect","late":"repair"}
TREATMENTS = {"primary_version":"svc_a", "alternate_version":"svc_b"}
CLOCKS = {"early":1,"late":40}


def world(shape, treatment, clock):
    w=ToyWorld()
    w.reset("concurrency",481)
    w.state["tasks"] = {
        f"t{i}":_task(f"t{i}",[f"t{d}" for d in ds],"svc_b" if i==len(shape)-1 else "svc_a")
        for i,ds in enumerate(shape)
    }
    for service in w.state["services"].values():
        service["bump_at"] = None
    w.state["services"][treatment]["bump_at"] = clock
    return w


def episode(shape, treatment, clock, first):
    w=world(shape,treatment,clock)
    action=ACTIONS[first]
    cost=0
    for _ in range(60):
        result=w.step(action)
        receipt=result["receipt"]
        if not receipt["authorized"]:
            raise AssertionError("unexpected unauthorized action")
        cost+=receipt["cost"]
        if result["terminal"]:
            return {"cost":cost,"committed":result["status"]=="COMMITTED",
                    "terminal_sha256":state_hash(w.state)}
        action=oracle_policy(result["observation"])
    raise AssertionError("timeout")


def measure():
    results={}
    for label,service in TREATMENTS.items():
        rows=[]
        for name,shape in SHAPES.items():
            a,b=[world(shape,service,c) for c in CLOCKS.values()]
            if a.observe()!=b.observe() or state_hash(a.state)==state_hash(b.state):
                raise AssertionError("paired observable state leaked the treatment")
            for condition,c in CLOCKS.items():
                runs={first:episode(shape,service,c,first) for first in ACTIONS}
                rows.append({"shape":name,"condition":condition,"runs":runs})
        totals=defaultdict(int)
        for row in rows:
            for first, result in row["runs"].items():
                totals[first]+=result["cost"]
            totals["frozen_history"]+=row["runs"][FROZEN_HISTORY[row["condition"]]]["cost"]
        results[label]={"totals":dict(totals),"rows":rows,
          "all_committed":all(x["committed"] for row in rows for x in row["runs"].values())}
    return {"schema":"aspace.wp01.structural-cue-controls.v1","worlds":12,"episodes":48,
            "source_sha":"9d40c129cd6191f331f44162de48df5b8561395b","results":results,
            "limits":"Three new hand-designed DAGs; identical observations within each pair. Frozen hand policy, not Nano. No acquisition cost included."}

if __name__=="__main__":
    print(json.dumps(measure(),indent=2,sort_keys=True))
