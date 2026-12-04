"""G0 preflight and real V5 Chronos-2 inference, never a simulated success.

Run next to triptych_autogluon_engine.py on the machine with D-N052 R1
weights mounted. No download. The only inputs are two fixed synthetic
series. JSON status is verified only after the canonical V5 engine returns
finite ordered quantiles twice, repeatably, with distinct medians.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import os
import sys
import time
from pathlib import Path

from aspace_precheck_weights import MODELS, WeightsNotMountedError, model_dir, weights_root

MODEL = "chronos-2"
FILE = "model.safetensors"
SIZE = 477_930_472  # D-N052 R1 model-manifest.json
MODULES = ("torch", "pandas", "chronos")


class Unavailable(RuntimeError):
    """A required local prerequisite is not ready."""


def preflight(root):
    folder = model_dir(MODEL, root)
    if not (folder / "config.json").is_file():
        raise Unavailable("missing local config.json")
    payload = folder / FILE
    if payload.stat().st_size != SIZE:
        raise Unavailable("incorrect weight length (or LFS pointer)")
    with payload.open("rb") as handle:
        digest = hashlib.file_digest(handle, "sha256").hexdigest()
    if digest != MODELS[MODEL]["weights_sha256"][FILE]:
        raise Unavailable("weight digest differs from D-N052 R1")
    missing = [m for m in MODULES if importlib.util.find_spec(m) is None]
    if missing:
        raise Unavailable("missing inference packages: " + ", ".join(missing))
    return digest


def valid_result(result):
    if result["model"] != MODEL:
        raise RuntimeError("unexpected provider or fallback")
    low, med, high = (result[key] for key in ("q10", "median", "q90"))
    if not all(math.isfinite(n) for n in (low, med, high)) or not low <= med <= high:
        raise RuntimeError("invalid quantiles")
    return med


def run(root):
    digest = preflight(root)
    # Keep the Hugging Face and Transformers loaders offline even if user
    # environment was not explicitly configured for offline execution.
    os.environ["HF_HUB_OFFLINE"] = os.environ["TRANSFORMERS_OFFLINE"] = "1"
    from triptych_autogluon_engine import TriptychWargameOrchestrator

    engine = TriptychWargameOrchestrator(
        execution_profile="b2b_commercial", weights_root=root)
    inputs = ([10.0 + i * 0.25 for i in range(48)],
              [90.0 - i * 0.25 for i in range(48)])
    start = time.monotonic()
    outputs = [engine.forecast_multivariate_series([s], horizon=1) for s in inputs]
    medians = [valid_result(r) for r in outputs]
    if medians[0] == medians[1]:
        raise RuntimeError("probe inputs gave identical medians")
    repeated = [engine.forecast_multivariate_series([s], horizon=1) for s in inputs]
    if outputs != repeated:
        raise RuntimeError("same-process repeat diverged")
    return {"status": "verified", "model": MODEL, "weights_sha256": digest,
            "query_kind": "synthetic, two inputs and same-process repeat",
            "elapsed_s": round(time.monotonic() - start, 3), "outputs": outputs}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--weights-root", type=Path, default=weights_root())
    args = parser.parse_args()
    try:
        result = run(args.weights_root)
    except (WeightsNotMountedError, Unavailable, ImportError) as exc:
        print(json.dumps({"status": "unavailable", "model": MODEL,
                          "reason": str(exc).replace(str(args.weights_root), "<weights-root>")},
                         sort_keys=True))
        return 2
    except Exception as exc:
        # Local loader failures are not a nominal receipt. Keep error output
        # free of private dataset paths or provider credentials.
        print(json.dumps({"status": "invalid", "model": MODEL,
                          "reason": type(exc).__name__}, sort_keys=True))
        return 3
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
