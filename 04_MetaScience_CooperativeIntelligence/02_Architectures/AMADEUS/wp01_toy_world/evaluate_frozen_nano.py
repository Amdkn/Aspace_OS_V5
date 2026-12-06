"""Run the precommitted CPU Nano candidates once on structural test.

No hyperparameter changes, seed selection, or learning from test. Verify the
reconstructed weights against the pre-test Git receipt before any test rollout.
    OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 evaluate_frozen_nano.py
"""
from __future__ import annotations

import json
from pathlib import Path

from benchmark_nano_controls import benchmark
from dataset_structural_holdout import VERSION
from nano_4x128_cpu import fit, validate

HERE = Path(__file__).resolve().parent
FREEZE = "6b82b3404e48ad70615d673d38852c4b7a947064"


def run():
    frozen = json.loads((HERE / "data" / "nano_4x128_validation.json").read_text(encoding="utf-8"))
    if frozen["generator"] != VERSION or frozen["test_run"] or not frozen["repeated_weights_and_trajectories_match"]:
        raise ValueError("invalid or already used pre-test receipt")
    models = []
    for expected in frozen["runs"]:
        reproduced, model = fit(expected["seed"], expected["epochs"], return_model=True)
        if reproduced != expected:
            raise ValueError(f"pre-test weights or validation diverged: seed {expected['seed']}")
        models.append((expected, model))
    controls = benchmark("test")
    results = [
        {"seed": cfg["seed"], "epochs": cfg["epochs"], "weights_sha256": cfg["weights_sha256"],
         "test": validate(model, "test")} for cfg, model in models
    ]
    return {"model": frozen["model"], "generator": VERSION, "pretest_commit": FREEZE,
            "frozen_runs_matched": len(models), "test_split": controls["split"],
            "scope": controls["split_scope"], "device": frozen["device"],
            "controls": {name: value["summary"] for name, value in controls["controls"].items()},
            "runs": results}


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True, indent=2))
