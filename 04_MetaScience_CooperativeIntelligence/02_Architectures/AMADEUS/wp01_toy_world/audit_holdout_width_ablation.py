"""Judge-only width ablation for the frozen WP01 structural holdout."""
from copy import deepcopy
import json
from pathlib import Path

from audit_split_isolation import fingerprint
from dataset_structural_holdout import StructuralWorld
from toy_world import FAMILIES, ToyWorld


def compare(manifest):
    splits = ("train", "validation", "test")
    actual, normalized = ({s: [] for s in splits} for _ in range(2))
    measured_widths = {}
    for split in splits:
        widths = set()
        for family in FAMILIES:
            for seed in manifest["splits"][split]["seeds"]:
                base, structural = ToyWorld(), StructuralWorld()
                base.reset(family, seed)
                structural.reset(family, seed)
                actual[split].append(fingerprint(structural.state))
                restored = deepcopy(structural.state)
                original_tasks = set(base.state["tasks"])
                added = set(restored["tasks"]) - original_tasks
                width = len(added)
                for name in added:
                    if restored["tasks"].pop(name)["deps"]:
                        raise AssertionError("unexpected dependency in an added root")
                restored["budget"] -= 4 * width
                if restored != base.state:
                    raise AssertionError("width ablation changed more than added roots and budget")
                normalized[split].append(fingerprint(restored))
                widths.add(width)
        if not widths:
            raise ValueError("empty split")
        measured_widths[split] = sorted(widths)
    comparisons = {}
    for first, second in (("train", "validation"), ("train", "test"), ("validation", "test")):
        before, ablated = set(actual[first]), set(normalized[first])
        comparisons[first + "__" + second] = {
            "later_cases": len(actual[second]),
            "exact_structural_repeats": sum(x in before for x in actual[second]),
            "repeats_without_width_extension": sum(x in ablated for x in normalized[second]),
        }
    return {"measured_added_root_counts": measured_widths, "comparisons": comparisons}


if __name__ == "__main__":
    manifest = Path(__file__).with_name("data") / "manifest.json"
    print(json.dumps(compare(json.loads(manifest.read_text(encoding="utf-8"))),
                     indent=2, sort_keys=True))
