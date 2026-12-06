"""Offline loader for the frozen AMADEUS Nano 4x128 SafeTensors release.

From wp01_toy_world, with NumPy 2.3.5 (the reference):
    OPENBLAS_NUM_THREADS=1 python nano_safetensors.py 17 /local/nano-4x128-seed-17.safetensors

The CLI replays the pinned validation missions; the Python API only loads
weights. No download, fit, credentials or real-world action execution. This
is a deliberately narrow reader, not a general-purpose SafeTensors library.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

import numpy as np

import nano_4x128_cpu as nano
from nano_portable import BYTES, SHAPES, frozen_run

MAX_HEADER = 4096


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key in SafeTensors header")
        result[key] = value
    return result


def load_checkpoint(path, seed):
    """Load a local file only if its tensors match the named pre-test freeze."""
    _, freeze = frozen_run(seed)
    with Path(path).open("rb") as stream:
        prefix = stream.read(8)
        size = int.from_bytes(prefix, "little")
        if len(prefix) != 8 or not 0 < size <= MAX_HEADER:
            raise ValueError("invalid SafeTensors header size")
        raw = stream.read(size)
        data = stream.read(BYTES + 1)
    if len(raw) != size or not raw.startswith(b"{") or len(data) != BYTES:
        raise ValueError("invalid SafeTensors length or JSON header")
    hdr = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
    metadata = hdr.pop("__metadata__", {})
    if not isinstance(metadata, dict) or not all(isinstance(v, str) for v in metadata.values()):
        raise ValueError("invalid SafeTensors metadata")
    if set(hdr) != set(SHAPES):
        raise ValueError("checkpoint does not have the frozen 4x128 tensors")
    chunks, ranges = {}, []
    for key, shape in SHAPES.items():
        spec = hdr[key]
        if not isinstance(spec, dict) or set(spec) != {"dtype", "shape", "data_offsets"}:
            raise ValueError(f"invalid tensor descriptor: {key}")
        dims, offsets = spec["shape"], spec["data_offsets"]
        if (spec["dtype"] != "F32" or not isinstance(dims, list)
                or any(type(n) is not int for n in dims) or tuple(dims) != shape
                or not isinstance(offsets, list) or len(offsets) != 2
                or any(type(n) is not int for n in offsets)):
            raise ValueError(f"wrong tensor type, shape or offsets: {key}")
        start, end = offsets
        if not (0 <= start < end <= BYTES and end - start == 4 * math.prod(shape)):
            raise ValueError(f"incorrect tensor size: {key}")
        ranges.append((start, end))
        chunks[key] = data[start:end]
    cursor = 0
    for start, end in sorted(ranges):
        if start != cursor:
            raise ValueError("gap or overlap in tensor data")
        cursor = end
    if cursor != BYTES:
        raise ValueError("trailing unclaimed tensor data")
    ordered = b"".join(chunks[key] for key in sorted(SHAPES))
    if hashlib.sha256(ordered).hexdigest() != freeze["weights_sha256"]:
        raise ValueError("tensors do not match the named frozen checkpoint")
    model = nano.Nano.__new__(nano.Nano)
    model.p = {key: np.frombuffer(chunks[key], dtype="<f4").reshape(shape)
               .astype(np.float32, copy=True) for key, shape in SHAPES.items()}
    return model


def replay(path, seed):
    numpy_version, expected = frozen_run(seed)
    actual = nano.validate(load_checkpoint(path, seed))
    if actual != expected["validation"]:
        raise ValueError(f"validation trajectory mismatch (reference NumPy {numpy_version})")
    return {"seed": seed, "numpy": np.__version__, "parameters": BYTES // 4,
            "frozen_tensors_sha256": expected["weights_sha256"], "validation": actual}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("seed", type=int, choices=(17, 23, 41))
    cli.add_argument("checkpoint", type=Path)
    args = cli.parse_args()
    print(json.dumps(replay(args.checkpoint, args.seed), sort_keys=True))
