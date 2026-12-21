"""Audit topology/dynamics overlap between AMADEUS Toy World splits.

Run beside dataset.py: python3 audit_split_isolation.py [--strict].
This is a judge-only audit: do not feed the hidden state into the model.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path

from dataset import SPLIT_RANGES
from toy_world import FAMILIES, ToyWorld


def fingerprint(snapshot):
    # A fresh seed is not evidence of a fresh scenario. Preserve every
    # field except the seed itself, including hidden transition schedules.
    data = {k: v for k, v in snapshot.items() if k != "seed"}
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def audit(manifest):
    if manifest["families"] != FAMILIES or set(manifest["splits"]) != set(SPLIT_RANGES):
        raise ValueError("manifest and generator disagree on families or splits")
    index = {}
    for split, record in manifest["splits"].items():
        seeds = record["seeds"]
        if (not isinstance(seeds, list) or not seeds
                or any(type(seed) is not int or seed not in SPLIT_RANGES[split] for seed in seeds)
                or len(set(seeds)) != len(seeds)):
            raise ValueError(f"{split}: expected a nonempty list of distinct integer seeds in range")
        env = ToyWorld()
        index[split] = {}
        for family in FAMILIES:
            rows = defaultdict(set)
            for seed in seeds:
                observation = env.reset(family, seed)
                rows["observable"].add(fingerprint(observation))
                rows["dynamics"].add(fingerprint(env.state))
            index[split][family] = rows

    pairs = []
    for source, held_out in (("train", "validation"), ("train", "test"),
                             ("validation", "test")):
        stats = {}
        for family in FAMILIES:
            stats[family] = {}
            for kind in ("observable", "dynamics"):
                earlier = index[source][family][kind]
                later = index[held_out][family][kind]
                stats[family][kind] = {
                    "shared": len(earlier & later),
                    "held_out_unique": len(later),
                }
        pairs.append({"source": source, "held_out": held_out, "by_family": stats,
                      "shared_dynamics": sum(x["dynamics"]["shared"] for x in stats.values()),
                      "held_out_dynamics": sum(x["dynamics"]["held_out_unique"] for x in stats.values())})
    return {"seed_ranges_disjoint": True,
            "scenario_dynamics_disjoint": not any(p["shared_dynamics"] for p in pairs),
            "pairs": pairs}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path,
                        default=Path(__file__).resolve().parent / "data" / "manifest.json")
    parser.add_argument("--strict", action="store_true",
                        help="fail when dynamics overlap across splits")
    args = parser.parse_args()
    result = audit(json.loads(args.manifest.read_text(encoding="utf-8")))
    print(json.dumps(result, indent=2, sort_keys=True))
    return int(args.strict and not result["scenario_dynamics_disjoint"])


if __name__ == "__main__":
    raise SystemExit(main())
