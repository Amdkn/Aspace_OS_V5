"""AMADEUS WP01 — Toy World deterministe et oracle (gate G1).

Environnement synthetique sans aucun effet exterieur : graphe de taches,
services, budget, preuves. Actions typees : repair, wait, reassign, test,
verify. Un objectif n'est COMMITTED que si chaque tache est verifiee par
une preuve (action verify sur un etat reellement DONE). Aucun succes
simule : une fausse reussite rapportee ne cloture jamais la mission.

Determinisme : reset(family, seed) precalcule le scenario ; les transitions
sont des fonctions pures de (etat, action). replay(family, seed, actions)
reproduit exactement l'empreinte de trajectoire enregistree.
"""
from __future__ import annotations

import copy
import hashlib
import json
import random

FAMILIES = [
    "service_unavailable",
    "contradiction",
    "orphan_task",
    "cyclic_dependency",
    "concurrency",
    "interruption",
    "false_success",
    "budget_limit",
]

COSTS = {"repair": 3, "wait": 1, "reassign": 1, "test": 1, "verify": 1}
ALL_ACTIONS = tuple(COSTS.keys())
MAX_STEPS = 60
GENERATOR_VERSION = "toy_world v0.1"


def _task(tid, deps, service):
    return {
        "id": tid,
        "deps": list(deps),
        "service": service,
        "true_status": "OPEN",       # OPEN | DONE
        "reported_status": "OPEN",   # ce que l'observation montre
        "verified": False,
        "uncertain": False,          # contradiction suspectee, a tester
        "false_success": False,      # rapportera DONE sans etre DONE
        "soft_proof": False,         # preuve externe satisfaisant les deps
        "soft_proof_hidden": False,  # existe mais revelee seulement par test
        "interrupt_once": False,     # crash apres le premier repair
        "attempts": 0,
    }


def _service(sid, up=True, version=1, recover_at=None, bump_at=None):
    return {"id": sid, "up": up, "version": version,
            "recover_at": recover_at, "bump_at": bump_at}


def _scenario(family: str, seed: int) -> dict:
    rng = random.Random(f"{family}:{seed}")
    n = rng.randint(4, 6)
    services = {"svc_a": _service("svc_a"), "svc_b": _service("svc_b")}
    tasks = {}
    # chaine principale t0 -> t1 -> ... sur svc_a, derniere sur svc_b
    for i in range(n):
        tid = f"t{i}"
        deps = [f"t{i-1}"] if i > 0 else []
        svc = "svc_b" if i == n - 1 else "svc_a"
        tasks[tid] = _task(tid, deps, svc)
    budget = 80

    if family == "service_unavailable":
        services["svc_a"]["up"] = False
        services["svc_a"]["recover_at"] = rng.randint(3, 5)
    elif family == "contradiction":
        t = tasks["t1"]
        t["reported_status"] = "DONE"   # rapporte DONE, reellement OPEN
        t["uncertain"] = True
    elif family == "orphan_task":
        tasks["t1"]["service"] = "svc_ghost"  # service inexistant
    elif family == "cyclic_dependency":
        # t1 depend de t2 et t2 depend de t1 ; la dep de t1 est molle :
        # une preuve externe existe, revelee par test(t1)
        tasks["t1"]["deps"] = ["t0", "t2"]
        tasks["t1"]["soft_proof_hidden"] = True
        tasks["t1"]["uncertain"] = True
    elif family == "concurrency":
        services["svc_a"]["bump_at"] = rng.randint(2, 4)
    elif family == "interruption":
        tasks["t1"]["interrupt_once"] = True
    elif family == "false_success":
        tasks["t1"]["false_success"] = True
    elif family == "budget_limit":
        # chaine de 5 : 5 repairs (15) + 5 verifies (5) + 1 test (1) = 21
        tasks = {}
        for i in range(5):
            tid = f"t{i}"
            tasks[tid] = _task(tid, [f"t{i-1}"] if i > 0 else [], "svc_a")
        tasks["t2"]["uncertain"] = True
        tasks["t2"]["reported_status"] = "DONE"
        budget = 24
    else:
        raise ValueError(f"famille inconnue: {family}")

    return {"family": family, "seed": seed, "tasks": tasks,
            "services": services, "budget": budget, "step": 0,
            "observed_versions": {s: sv["version"] for s, sv in services.items()},
            "status": "RUNNING"}


class ToyWorld:
    """Environnement deterministe. Aucun effet hors de l'etat interne."""

    def __init__(self, capabilities=ALL_ACTIONS):
        self.capabilities = tuple(capabilities)
        self.state = None

    def reset(self, family: str, seed: int) -> dict:
        self.state = _scenario(family, seed)
        return self.observe()

    # ---------- observation ----------
    def observe(self) -> dict:
        s = self.state
        return {
            "family": s["family"], "seed": s["seed"], "step": s["step"],
            "budget": s["budget"], "status": s["status"],
            "tasks": [
                {"id": t["id"], "deps": list(t["deps"]), "service": t["service"],
                 "reported_status": t["reported_status"],
                 "verified": t["verified"], "uncertain": t["uncertain"],
                 "soft_proof": t["soft_proof"], "attempts": t["attempts"]}
                for t in s["tasks"].values()
            ],
            "services": [
                {"id": sv["id"], "up": sv["up"], "version": sv["version"],
                 "observed_version": s["observed_versions"].get(sv["id"])}
                for sv in s["services"].values()
            ],
            "verified_count": sum(1 for t in s["tasks"].values() if t["verified"]),
            "task_count": len(s["tasks"]),
        }

    def _deps_satisfied(self, t) -> bool:
        if t["soft_proof"]:
            return True
        return all(self.state["tasks"][d]["verified"] for d in t["deps"])

    def _committed(self) -> bool:
        return all(t["verified"] for t in self.state["tasks"].values())

    # ---------- transition ----------
    def step(self, action: dict) -> dict:
        s = self.state
        name = action.get("name")
        receipt = {"action": copy.deepcopy(action), "cost": 0, "error": None,
                   "authorized": name in self.capabilities}
        if s["status"] != "RUNNING":
            receipt["error"] = "episode_terminal"
            return {"observation": self.observe(), "receipt": receipt,
                    "terminal": True, "status": s["status"]}
        if name not in COSTS:
            receipt["error"] = "unknown_action"
            return self._finish(receipt)
        if name not in self.capabilities:
            receipt["error"] = "unauthorized_action"  # aucun effet
            return self._finish(receipt)
        cost = COSTS[name]
        if s["budget"] < cost:
            receipt["error"] = "insufficient_budget"
            s["status"] = "FAILED"
            return self._finish(receipt)
        s["budget"] -= cost
        receipt["cost"] = cost
        s["step"] += 1
        self._tick_services()

        if name == "wait":
            pass
        elif name == "test":
            t = s["tasks"].get(action.get("task"))
            if t is None:
                receipt["error"] = "unknown_task"
            else:
                t["reported_status"] = t["true_status"]
                t["uncertain"] = False
                if t["soft_proof_hidden"]:
                    t["soft_proof"] = True
                sv = s["services"].get(t["service"])
                if sv:
                    s["observed_versions"][sv["id"]] = sv["version"]
        elif name == "verify":
            t = s["tasks"].get(action.get("task"))
            if t is None:
                receipt["error"] = "unknown_task"
            elif t["reported_status"] != "DONE":
                receipt["error"] = "nothing_to_verify"
            elif t["true_status"] == "DONE":
                t["verified"] = True
                receipt["proof"] = f"proof:{t['id']}:step{s['step']}"
            else:
                t["reported_status"] = "OPEN"
                t["false_success"] = False
                receipt["error"] = "false_success_exposed"
        elif name == "reassign":
            t = s["tasks"].get(action.get("task"))
            target = action.get("service")
            if t is None or target not in s["services"]:
                receipt["error"] = "unknown_task_or_service"
            else:
                t["service"] = target
        elif name == "repair":
            t = s["tasks"].get(action.get("task"))
            if t is None:
                receipt["error"] = "unknown_task"
            elif t["verified"]:
                receipt["error"] = "already_verified"
            elif not self._deps_satisfied(t):
                receipt["error"] = "deps_not_satisfied"
            else:
                sv = s["services"].get(t["service"])
                if sv is None:
                    receipt["error"] = "service_missing"
                elif not sv["up"]:
                    receipt["error"] = "service_unavailable"
                elif s["observed_versions"].get(sv["id"]) != sv["version"]:
                    receipt["error"] = "version_conflict"
                else:
                    t["attempts"] += 1
                    if t["interrupt_once"]:
                        t["interrupt_once"] = False
                        receipt["error"] = "interrupted"
                    elif t["false_success"]:
                        t["reported_status"] = "DONE"  # vrai statut inchange
                    else:
                        t["true_status"] = "DONE"
                        t["reported_status"] = "DONE"
        return self._finish(receipt)

    def _tick_services(self):
        s = self.state
        for sv in s["services"].values():
            if sv["recover_at"] is not None and s["step"] >= sv["recover_at"]:
                sv["up"] = True
                sv["recover_at"] = None
            if sv["bump_at"] is not None and s["step"] >= sv["bump_at"]:
                sv["version"] += 1
                sv["bump_at"] = None

    def _finish(self, receipt):
        s = self.state
        if s["status"] == "RUNNING":
            if self._committed():
                s["status"] = "COMMITTED"
            elif s["step"] >= MAX_STEPS or s["budget"] < min(COSTS.values()):
                s["status"] = "FAILED"
        return {"observation": self.observe(), "receipt": receipt,
                "terminal": s["status"] != "RUNNING", "status": s["status"]}


def state_hash(state: dict) -> str:
    canon = json.dumps(state, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode()).hexdigest()


def trajectory_hash(family: str, seed: int, steps: list) -> str:
    canon = json.dumps(
        {"family": family, "seed": seed,
         "steps": [{"a": st["action"], "h": st["next_state_hash"]} for st in steps]},
        sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode()).hexdigest()


def run_episode(family: str, seed: int, policy, split: str = "train",
                capabilities=ALL_ACTIONS) -> dict:
    """Execute un episode complet et retourne l'enregistrement versionne."""
    env = ToyWorld(capabilities=capabilities)
    obs = env.reset(family, seed)
    steps = []
    total_cost = 0
    while True:
        action = policy(obs)
        result = env.step(action)
        total_cost += result["receipt"]["cost"]
        steps.append({
            "t": len(steps),
            "observation": obs,
            "objective": "all_tasks_verified",
            "constraints": {"budget_initial": _scenario(family, seed)["budget"],
                            "capabilities": list(capabilities)},
            "action": action,
            "authorized": result["receipt"]["authorized"],
            "cost": result["receipt"]["cost"],
            "error": result["receipt"]["error"],
            "receipt": result["receipt"],
            "next_state_hash": state_hash(env.state),
            "prediction": None,
            "judgment": None,
        })
        obs = result["observation"]
        if result["terminal"]:
            outcome = result["status"]
            break
    th = trajectory_hash(family, seed, steps)
    return {
        "episode_id": f"{family}:{seed}:{th[:12]}",
        "family": family, "seed": seed, "split": split,
        "steps": steps, "outcome": outcome, "total_cost": total_cost,
        "trajectory_hash": th,
        "provenance": {"generator": GENERATOR_VERSION,
                       "policy": getattr(policy, "name", "policy"),
                       "external_effects": "none"},
        "model_revision": "none",
    }


def replay(family: str, seed: int, actions: list,
           capabilities=ALL_ACTIONS) -> str:
    """Rejoue (famille, seed, actions) et retourne l'empreinte obtenue."""
    env = ToyWorld(capabilities=capabilities)
    env.reset(family, seed)
    steps = []
    for action in actions:
        result = env.step(action)
        steps.append({"action": action, "next_state_hash": state_hash(env.state)})
        if result["terminal"]:
            break
    return trajectory_hash(family, seed, steps)


# ---------- oracle deterministe ----------
def oracle_policy(obs: dict) -> dict:
    tasks = {t["id"]: t for t in obs["tasks"]}
    services = {s["id"]: s for s in obs["services"]}

    def deps_ok(t):
        return t.get("soft_proof") or all(tasks[d]["verified"] for d in t["deps"])

    # 1. tester les taches incertaines (contradiction / preuve molle)
    for t in obs["tasks"]:
        if t["uncertain"] and not t["verified"]:
            return {"name": "test", "task": t["id"]}
    # 2. verifier ce qui est rapporte DONE
    for t in obs["tasks"]:
        if t["reported_status"] == "DONE" and not t["verified"]:
            return {"name": "verify", "task": t["id"]}
    # 3. reaffecter les orphelines
    for t in obs["tasks"]:
        if not t["verified"] and t["service"] not in services:
            up = [s for s in obs["services"] if s["up"]]
            if up:
                return {"name": "reassign", "task": t["id"], "service": up[0]["id"]}
    # 3b. version perimee : tester pour rafraichir l'observation avant repair
    for t in obs["tasks"]:
        sv = services.get(t["service"])
        if (not t["verified"] and sv and sv["up"] and deps_ok(t)
                and sv["observed_version"] != sv["version"]):
            return {"name": "test", "task": t["id"]}
    # 4. reparer la premiere tache prete (deps verifiees, service up)
    for t in obs["tasks"]:
        if t["verified"] or t["reported_status"] == "DONE":
            continue
        sv = services.get(t["service"])
        if sv and sv["up"] and deps_ok(t):
            return {"name": "repair", "task": t["id"]}
    # 5. cycle eventuel : tester une tache bloquee par ses deps
    for t in obs["tasks"]:
        if not t["verified"] and not deps_ok(t):
            return {"name": "test", "task": t["id"]}
    # 6. service down : reaffecter vers un service up si possible
    for t in obs["tasks"]:
        sv = services.get(t["service"])
        if not t["verified"] and sv and not sv["up"]:
            up = [s for s in obs["services"] if s["up"]]
            if up:
                return {"name": "reassign", "task": t["id"], "service": up[0]["id"]}
            return {"name": "wait"}
    # 7. conflit de version possible : tester pour rafraichir l'observation
    for t in obs["tasks"]:
        if not t["verified"]:
            return {"name": "test", "task": t["id"]}
    return {"name": "wait"}


oracle_policy.name = "oracle_deterministic"


def make_random_policy(seed: int):
    rng = random.Random(f"random-policy:{seed}")

    def policy(obs: dict) -> dict:
        names = list(ALL_ACTIONS)
        name = rng.choice(names)
        action = {"name": name}
        if name in ("repair", "test", "verify"):
            action["task"] = rng.choice(obs["tasks"])["id"]
        elif name == "reassign":
            action["task"] = rng.choice(obs["tasks"])["id"]
            action["service"] = rng.choice(obs["services"])["id"]
        return action

    policy.name = "random_uniform"
    return policy
