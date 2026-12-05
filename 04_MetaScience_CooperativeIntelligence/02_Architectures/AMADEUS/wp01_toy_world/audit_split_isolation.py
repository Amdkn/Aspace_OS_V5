"""Audit G1 seed isolation vs. exact initial-world isolation (stdlib only).

Run: python3 audit_split_isolation.py. The seed label is excluded; all transition
state, including hidden service schedules, is retained. This does not measure
memorization by a model, nor invalidate deterministic replay.
"""
import argparse
import hashlib
import json
from pathlib import Path

from dataset import SPLIT_RANGES
from toy_world import FAMILIES, GENERATOR_VERSION, ToyWorld

SPLITS = ("train", "validation", "test")
MANIFEST = Path(__file__).with_name("data") / "manifest.json"


def fingerprint(state):
    if "seed" not in state:
        raise ValueError("Expected an initial Toy World state with seed provenance")
    material = {key: value for key, value in state.items() if key != "seed"}
    canonical = json.dumps(material, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def audit(manifest):
    if tuple(manifest["families"]) != tuple(FAMILIES) or manifest["generator"] != GENERATOR_VERSION:
        raise ValueError("Manifest does not match the audited generator")
    if set(manifest["splits"]) != set(SPLITS):
        raise ValueError("Manifest must contain exactly train, validation, and test")
    split_info = {}
    coverage = {split: {} for split in SPLITS}
    for split in SPLITS:
        seeds = manifest["splits"][split]["seeds"]
        if not seeds or any(type(seed) is not int for seed in seeds) or len(set(seeds)) != len(seeds):
            raise ValueError(f"Invalid seed list for {split}")
        if any(seed not in SPLIT_RANGES[split] for seed in seeds):
            raise ValueError(f"Seed outside the declared range for {split}")
        split_info[split] = seeds
        world = ToyWorld()
        for family in FAMILIES:
            by_seed = {}
            for seed in seeds:
                world.reset(family, seed)
                by_seed[seed] = fingerprint(world.state)
            coverage[split][family] = by_seed
    if sum(map(len, split_info.values())) != len(set().union(*map(set, split_info.values()))):
        raise ValueError("The manifest reuses seed identifiers across splits")

    comparisons = {}
    for earlier, later in (("train", "validation"), ("train", "test"), ("validation", "test")):
        families = {}
        for family in FAMILIES:
            left = coverage[earlier][family]
            right = coverage[later][family]
            first = {}
            for seed in sorted(left):
                first.setdefault(left[seed], seed)
            collisions = [[first[sig], seed] for seed, sig in right.items() if sig in first]
            families[family] = {
                "later_cases": len(right),
                "later_cases_seen_earlier": len(collisions),
                "distinct_shared_worlds": len(set(left.values()) & set(right.values())),
                "first_witness_seeds": collisions[0] if collisions else None,
            }
        comparisons[f"{earlier}__{later}"] = {
            "later_cases": sum(row["later_cases"] for row in families.values()),
            "later_cases_seen_earlier": sum(row["later_cases_seen_earlier"] for row in families.values()),
            "families": families,
        }
    return {
        "generator": GENERATOR_VERSION,
        "seed_labels_disjoint": True,
        "fingerprint_excludes": ["seed"],
        "unit": "family/seed initial world, independent of policy",
        "comparisons": comparisons,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--strict", action="store_true",
                        help="exit 1 if any exact initial world was seen in an earlier split")
    args = parser.parse_args()
    try:
        result = audit(json.loads(args.manifest.read_text(encoding="utf-8")))
    except (OSError, KeyError, TypeError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, sort_keys=True, indent=2))
    return int(args.strict and any(
        pair["later_cases_seen_earlier"] for pair in result["comparisons"].values()
    ))


if __name__ == "__main__":
    raise SystemExit(main())
