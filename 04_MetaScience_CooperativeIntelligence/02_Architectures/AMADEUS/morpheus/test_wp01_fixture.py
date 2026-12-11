"""Integration smoke test of Morpheus with deterministic WP01 simulator bytes."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

from admission import preflight_bundle


def pack(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sha(data):
    return hashlib.sha256(data).hexdigest()


class WP01FixtureTest(unittest.TestCase):
    def test_replayed_wp01_passes_fixture_only(self):
        wp01 = Path(__file__).resolve().parent.parent / "wp01_toy_world"
        sys.path.insert(0, str(wp01))
        try:
            from dataset import generate
            from toy_world import ToyWorld, state_hash
            pinned = json.loads((wp01 / "data" / "manifest.json").read_bytes())
            receipts, blobs, rows = {}, {}, []
            with tempfile.TemporaryDirectory() as directory:
                observed = generate(directory)
                self.assertEqual(json.loads(pack(observed)), pinned)
                for j, split in enumerate(("train", "validation", "test")):
                    index = pinned["splits"][split]
                    artifact = (Path(directory) / index["file"]).read_bytes()
                    digest = sha(artifact)
                    self.assertEqual(digest, index["sha256"])
                    episode = json.loads(artifact.splitlines()[0])
                    self.assertEqual(episode["split"], split)
                    first = episode["steps"][0]
                    env = ToyWorld(capabilities=first["constraints"]["capabilities"])
                    initial = env.reset(episode["family"], episode["seed"])
                    self.assertEqual(initial, first["observation"])
                    next_obs = env.step(first["action"])["observation"]
                    self.assertEqual(state_hash(env.state), first["next_state_hash"])
                    # Fabricated clock for this integration test, not observed dates.
                    t = 1000 * j
                    rows.append(dict(artifact_sha256=digest,
                                     content_sha256=sha(pack([initial, first["action"], next_obs])),
                                     trajectory_id=episode["episode_id"], split=split,
                                     feature_latest_at=t, decision_at=t+1, target_observed_at=t+2))
                    receipts[digest] = dict(artifact_sha256=digest, tier="verified",
                                            source_kind="deterministic_simulator")
                    blobs[digest] = artifact

            manifest = pack(rows)
            approved = sha(manifest)
            self.assertEqual(preflight_bundle(manifest, approved, blobs, receipts,
                                               mode="fixture"), [])
            self.assertEqual(len(preflight_bundle(manifest, approved, blobs, receipts,
                                                  mode="training")), 3)
            altered = dict(blobs)
            altered[rows[0]["artifact_sha256"]] += b"\n"
            self.assertEqual(preflight_bundle(manifest, approved, altered, receipts,
                                               mode="fixture"),
                             ["artifact[0]: missing or byte digest mismatch"])
        finally:
            sys.path.remove(str(wp01))


if __name__ == "__main__":
    unittest.main()
