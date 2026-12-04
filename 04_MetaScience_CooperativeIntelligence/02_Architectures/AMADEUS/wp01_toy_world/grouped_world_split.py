"""Construct a prospective WP01 split by exact initial world, not seed label.

Uses a frozen v0.1 manifest and all 100 generator seeds. Historical training
worlds stay in train. An unsupported family is visibly excluded from scoring;
its cases remain in train. This is an allocation manifest, not blind evidence,
a trajectory split, or a guarantee of structural generalization.
"""
import json

from audit_split_isolation import MANIFEST, fingerprint
from toy_world import FAMILIES, GENERATOR_VERSION, ToyWorld

SPLITS = ("train", "validation", "test")
SEEDS = range(100)


def allocate(groups, known_train):
    if not known_train <= groups.keys():
        raise ValueError("Historical training worlds missing from candidate pool")
    novel = sorted(groups.keys() - known_train)
    if len(novel) < 2:
        return {key: "train" for key in groups}, "insufficient_novel_worlds"
    # Keep the allocation deterministic without consulting task outcomes.
    result = {key: "train" for key in known_train}
    result.update({key: ("validation" if i % 2 == 0 else "test") for i, key in enumerate(novel)})
    return result, "eligible"


def build(manifest):
    if tuple(manifest["families"]) != tuple(FAMILIES) or manifest["generator"] != GENERATOR_VERSION:
        raise ValueError("Wrong historical manifest")
    historical = manifest["splits"]["train"]["seeds"]
    if not historical or any(type(seed) is not int or seed not in SEEDS for seed in historical):
        raise ValueError("Invalid historical training seeds")
    rows, families = [], {}
    world = ToyWorld()
    for family in FAMILIES:
        groups, known_train = {}, set()
        for seed in SEEDS:
            world.reset(family, seed)
            digest = fingerprint(world.state)
            groups.setdefault(digest, []).append(seed)
            if seed in historical:
                known_train.add(digest)
        split_by_world, eligibility = allocate(groups, known_train)
        totals = {split: 0 for split in SPLITS}
        for digest in sorted(groups):
            split = split_by_world[digest]
            totals[split] += 1
            rows.append({"family": family, "fingerprint": digest, "split": split,
                         "representative_seed": groups[digest][0],
                         "equivalent_seeds": groups[digest]})
        families[family] = {"status": eligibility, "unique_worlds": len(groups),
                            "historical_train_worlds": len(known_train), **totals}
    return {"schema_version": 1, "generator": GENERATOR_VERSION,
            "rule": "order novel exact worlds by SHA-256; alternate validation/test",
            "families": families, "worlds": rows}


if __name__ == "__main__":
    print(json.dumps(build(json.loads(MANIFEST.read_text(encoding="utf-8"))), sort_keys=True, indent=2))
