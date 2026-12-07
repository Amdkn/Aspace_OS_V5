"""Build or verify the frozen WP-A2 2x32 cache used by WP-C, with no network."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import shadow as S


def _deny_network(event, _):
    if event.startswith("socket.") or event in ("subprocess.Popen", "os.system"):
        raise RuntimeError("external operations are disabled during checkpoint handling")


def _block_fit(*_args, **_kwargs):
    raise ValueError("no verified checkpoint was available; retraining is forbidden in verify mode")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache_dir", type=Path)
    parser.add_argument("--verify-only", action="store_true", help="load without any training")
    args = parser.parse_args()
    sys.addaudithook(_deny_network)
    if args.verify_only:
        S.N.fit = _block_fit
    engine = S.Shadow(cache_dir=args.cache_dir if args.verify_only else None)
    reference = engine.frozen.challenger
    challenger = engine.challenger
    if not challenger.matches_wp_a2:
        raise SystemExit("weight digest does not match the frozen WP-A2 reference")
    target = challenger._cache_path(args.cache_dir, engine.spec, reference)
    if not args.verify_only:
        args.cache_dir.mkdir(parents=True, exist_ok=True)
        # Exclusive create: a valid previous checkpoint is never overwritten.
        with target.open("xb") as output:
            S.np.savez(output, __sha256__=S.np.array(challenger.weights_sha256),
                       **challenger.model.p)
    with target.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    print(json.dumps({
        "schema": "amadeus.wp_c.frozen_cache.v1",
        "mode": "verify" if args.verify_only else "build",
        "file": target.name, "file_sha256": digest, "bytes": target.stat().st_size,
        "weights_sha256": challenger.weights_sha256, "profile": reference["profile"],
        "seed": reference["seed"], "epochs": reference["epochs"],
        "feature_spec_sha256": engine.frozen.provenance["wp_a2_feature_spec_sha256"],
        "wp_a2_results_sha256": engine.frozen.provenance["wp_a2_results_sha256"],
        "numpy_version": S.np.__version__,
        "parameters": sum(a.size for a in challenger.model.p.values()),
        "from_cache": challenger.cache_status == "loaded",
    }, sort_keys=True))


if __name__ == "__main__":
    main()
