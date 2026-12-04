"""Portable CPU inference weights for the frozen AMADEUS Nano research candidate.

Export once (NumPy version from the freeze receipt; one BLAS thread):
    python nano_portable.py export 17 /tmp/nano-17.f32
Validate in another process without training:
    python nano_portable.py verify 17 /tmp/nano-17.f32

Format: float32 little-endian, C order, tensors sorted by name in the fixed
Nano 4x128 schema. The training-side receipt pins each payload SHA-256.
This is for the synthetic Toy World only, not an execution authority.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

import nano_4x128_cpu as nano
from dataset_structural_holdout import VERSION


RECEIPT = Path(__file__).resolve().parent / "data" / "nano_4x128_validation.json"
SHAPES = {
    "embed": (20, 128), "embed_b": (128,), "op": (128, 5), "op_b": (5,),
    "wait": (128, 1), "wait_b": (1,),
    **{f"{name}{i}": shape for i in range(4) for name, shape in
       (("token", (128, 128)), ("context", (128, 128)), ("bias", (128,)))},
}
BYTES = sum(int(np.prod(shape)) * 4 for shape in SHAPES.values())


def frozen_run(seed):
    receipt = json.loads(RECEIPT.read_text(encoding="utf-8"))
    if (receipt["generator"] != VERSION or receipt["model"] != "amadeus_nano_4x128"
            or receipt["test_run"] or not receipt["repeated_weights_and_trajectories_match"]):
        raise ValueError("unexpected freeze receipt")
    matches = [r for r in receipt["runs"] if r["seed"] == seed]
    if len(matches) != 1 or matches[0]["parameters"] * 4 != BYTES:
        raise ValueError("unrecognized seed or incompatible tensor schema")
    return receipt["numpy"], matches[0]


def load_weights(path, seed):
    _, expected = frozen_run(seed)
    with Path(path).open("rb") as stream:
        payload = stream.read(BYTES + 1)
    if len(payload) != BYTES:
        raise ValueError("incorrect weight length")
    if hashlib.sha256(payload).hexdigest() != expected["weights_sha256"]:
        raise ValueError("weights do not match the pre-test freeze")
    # All inference state is loaded from bytes; no RNG, fitting or pickle.
    model = nano.Nano.__new__(nano.Nano)
    model.p = {}
    offset = 0
    for name, shape in sorted(SHAPES.items()):
        count = int(np.prod(shape))
        arr = np.frombuffer(payload, dtype="<f4", count=count, offset=offset)
        model.p[name] = arr.reshape(shape).astype(np.float32, copy=True)
        offset += count * 4
    return model


def export_weights(path, seed):
    version, expected = frozen_run(seed)
    if np.__version__ != version:
        raise ValueError(f"export requires the freeze-time NumPy version ({version})")
    actual, model = nano.fit(seed, expected["epochs"], return_model=True)
    if actual != expected or {n: v.shape for n, v in model.p.items()} != SHAPES:
        raise ValueError("reconstruction diverged from the pre-test freeze")
    payload = b"".join(model.p[n].astype("<f4").tobytes(order="C") for n in sorted(SHAPES))
    if len(payload) != BYTES or hashlib.sha256(payload).hexdigest() != expected["weights_sha256"]:
        raise ValueError("serialization diverged from the pre-test freeze")
    with Path(path).open("xb") as stream:
        stream.write(payload)
    return expected["weights_sha256"]


def verify_weights(path, seed):
    _, expected = frozen_run(seed)
    report = nano.validate(load_weights(path, seed))
    if report != expected["validation"]:
        raise ValueError("imported validation trajectories diverged")
    return {"seed": seed, "weights_sha256": expected["weights_sha256"],
            "bytes": BYTES, "validation": report}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("export", "verify"))
    parser.add_argument("seed", type=int)
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    fn = export_weights if args.action == "export" else verify_weights
    print(json.dumps(fn(args.path, args.seed), sort_keys=True))
