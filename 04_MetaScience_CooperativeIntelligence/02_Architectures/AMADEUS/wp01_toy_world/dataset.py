"""Generation du dataset WP01 : episodes oracle + aleatoires, splits disjoints.

Regle de split (deterministe, par plages de seeds, toutes familles) :
train 0-69, validation 70-84, test 85-99. Aucun couple (famille, seed)
n'apparait dans deux splits. Deduplication par empreinte de trajectoire.
Le manifeste porte les SHA-256 des fichiers produits.
"""
from __future__ import annotations

import hashlib
import json
import os

from toy_world import FAMILIES, GENERATOR_VERSION, make_random_policy, oracle_policy, run_episode

SPLIT_RANGES = {"train": range(0, 70), "validation": range(70, 85), "test": range(85, 100)}


def split_of(seed: int) -> str:
    for name, rng in SPLIT_RANGES.items():
        if seed in rng:
            return name
    raise ValueError(f"seed hors plages: {seed}")


def generate(out_dir: str, seeds_per_split: dict | None = None) -> dict:
    """Genere les episodes et ecrit JSONL par split + manifest.json."""
    counts = dict({"train": 12, "validation": 6, "test": 6}
                  if seeds_per_split is None else seeds_per_split)
    if counts.keys() != SPLIT_RANGES.keys():
        raise ValueError("seed counts must specify exactly train, validation, and test")
    for split, rng in SPLIT_RANGES.items():
        count = counts[split]
        if type(count) is not int or not 1 <= count <= len(rng):
            raise ValueError(f"{split}: expected a seed count from 1 to {len(rng)}")
    os.makedirs(out_dir, exist_ok=True)
    manifest = {"generator": GENERATOR_VERSION, "split_rule": "seed ranges train 0-69, validation 70-84, test 85-99",
                "families": FAMILIES, "splits": {}}
    for split, rng in SPLIT_RANGES.items():
        seeds = list(rng)[: counts[split]]
        episodes, seen = [], set()
        for family in FAMILIES:
            for seed in seeds:
                for policy in (oracle_policy, make_random_policy(seed)):
                    ep = run_episode(family, seed, policy, split=split)
                    if ep["trajectory_hash"] in seen:
                        continue
                    seen.add(ep["trajectory_hash"])
                    episodes.append(ep)
        path = os.path.join(out_dir, f"{split}.jsonl")
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            for ep in episodes:
                fh.write(json.dumps(ep, ensure_ascii=False, sort_keys=True) + "\n")
        with open(path, "rb") as fh:
            digest = hashlib.sha256(fh.read()).hexdigest()
        outcomes = {}
        for ep in episodes:
            outcomes[ep["outcome"]] = outcomes.get(ep["outcome"], 0) + 1
        manifest["splits"][split] = {
            "file": f"{split}.jsonl", "episodes": len(episodes),
            "seeds": seeds, "outcomes": outcomes, "sha256": digest,
        }
    with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2, sort_keys=True)
    return manifest


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    m = generate(os.path.join(here, "data"))
    print(json.dumps(m, ensure_ascii=False, indent=2))
