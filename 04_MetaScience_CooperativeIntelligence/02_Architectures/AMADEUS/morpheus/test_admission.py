import hashlib
import json
import unittest

from admission import preflight, preflight_bundle


def sha(label):
    return hashlib.sha256(label.encode()).hexdigest()


class AdmissionTests(unittest.TestCase):
    def setUp(self):
        self.key = sha("artifact")
        self.receipts = {self.key: {
            "artifact_sha256": self.key, "tier": "verified",
            "source_kind": "independently_verified_transition",
        }}
        self.rows = [
            dict(artifact_sha256=self.key, content_sha256=sha(split), trajectory_id=split,
                 split=split, feature_latest_at=i*10, decision_at=i*10+1, target_observed_at=i*10+2)
            for i, split in enumerate(("train", "validation", "test"))
        ]

    def run_check(self, mode="training"):
        return preflight(self.rows, self.receipts, mode=mode)

    def test_verified_metadata_passes_without_loading_payloads(self):
        self.assertEqual(self.run_check(), [])

    def test_simulator_fixture_never_passes_training(self):
        self.receipts[self.key]["source_kind"] = "deterministic_simulator"
        self.assertEqual(self.run_check("fixture"), [])
        self.assertTrue(self.run_check())

    def test_agent_traces_and_decision_only_labels_not_admitted(self):
        for source in ("agent_trace", "human_decision_label"):
            with self.subTest(source=source):
                self.receipts[self.key].update(source_kind=source, tier="gold")
                self.assertTrue(self.run_check())

    def test_quarantine_and_missing_receipts_fail(self):
        self.receipts[self.key]["tier"] = "quarantine"
        self.assertTrue(self.run_check())
        self.receipts.clear()
        self.assertTrue(self.run_check())

    def test_tampered_identity_fails(self):
        self.receipts[self.key]["artifact_sha256"] = sha("different")
        self.assertTrue(self.run_check())

    def test_no_current_or_future_target_leakage(self):
        for decision, feature, target in [(1, 2, 3), (1, 1, 1), (1, 0, 0)]:
            with self.subTest(decision=decision, feature=feature, target=target):
                self.rows[0].update(decision_at=decision, feature_latest_at=feature,
                                    target_observed_at=target)
                self.assertIn("row[0]: invalid temporal order", self.run_check())

    def test_no_overlap_across_partitions(self):
        self.rows[1]["feature_latest_at"] = 2
        self.assertIn("temporal overlap: train/validation", self.run_check())

    def test_no_same_trajectory_or_content_across_splits(self):
        self.rows[2].update(trajectory_id=self.rows[0]["trajectory_id"],
                            content_sha256=self.rows[0]["content_sha256"])
        errors = self.run_check()
        self.assertIn("row[2]: trajectory crosses splits", errors)
        self.assertIn("row[2]: duplicate transition content", errors)

    def test_unexpected_fields_not_echoed(self):
        self.rows[0]["private_note"] = "secret-example-not-a-payload"
        self.assertNotIn("secret-example-not-a-payload", str(self.run_check()))
        self.assertTrue(self.run_check())

    def test_no_missing_split_or_boolean_timestamp(self):
        self.rows[-1]["target_observed_at"] = True
        self.assertIn("missing valid rows in a required split", self.run_check())


class BundleTests(unittest.TestCase):
    def setUp(self):
        demo = AdmissionTests()
        demo.setUp()
        self.payload = b"synthetic fixture bytes only"
        self.artifact = hashlib.sha256(self.payload).hexdigest()
        self.blobs = {self.artifact: self.payload}
        self.receipts = {self.artifact: dict(demo.receipts[demo.key],
                                            artifact_sha256=self.artifact)}
        for row in demo.rows:
            row["artifact_sha256"] = self.artifact
        self.manifest = json.dumps(demo.rows).encode("utf-8")
        self.approval = hashlib.sha256(self.manifest).hexdigest()

    def bundle(self):
        return preflight_bundle(self.manifest, self.approval, self.blobs,
                                self.receipts, mode="training")

    def test_matching_metadata_and_artifact_bytes(self):
        self.assertEqual(self.bundle(), [])

    def test_changed_manifest_even_if_equivalent_rejected(self):
        self.manifest += b"\n"
        self.assertEqual(self.bundle(), ["manifest bytes do not match the approved digest"])

    def test_missing_or_changed_artifact_rejected_without_echo(self):
        for blobs in ({}, {self.artifact: b"synthetic substituted payload"}):
            with self.subTest(present=bool(blobs)):
                self.blobs = blobs
                self.assertEqual(self.bundle(), ["artifact[0]: missing or byte digest mismatch"])

    def test_duplicate_json_members_rejected_even_if_digest_matches(self):
        self.manifest = b'[{"split":"train","split":"test"}]'
        self.approval = hashlib.sha256(self.manifest).hexdigest()
        self.assertEqual(self.bundle(), ["invalid manifest JSON"])

    def test_approved_hash_does_not_override_provenance(self):
        self.receipts[self.artifact]["source_kind"] = "agent_trace"
        self.assertIn("row[0]: source not admitted for training", self.bundle())


if __name__ == "__main__":
    unittest.main()
