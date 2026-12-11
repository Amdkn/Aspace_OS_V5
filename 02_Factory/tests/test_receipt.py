import copy
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from receipt import validate  # noqa: E402

H = "a" * 64


def good():
    return {
        "task_id": "t1", "request_id": "r1", "agent": "worker", "harness": "dsh", "model": "m",
        "inputs_sha256": H, "diff_sha256": None,
        "checks": [{"name": "unit", "command": "python -m unittest", "exit_code": 0, "output_sha256": H}],
        "verdict": "verified", "cost": {"usd": None, "tokens": None},
        "created_at": "2026-12-10T10:00:00.1234567+01:00",
    }


class ReceiptTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(validate(good()), [])
        r = good(); r["diff_sha256"] = H; r["cost"] = {"usd": 0.5, "tokens": 10}
        self.assertEqual(validate(r), [])

    def test_verified_needs_a_check(self):
        r = good(); r["checks"] = []
        self.assertTrue(any("au moins un check" in e for e in validate(r)))
        r["verdict"] = "pending"
        self.assertEqual(validate(r), [])

    def test_verified_needs_all_exit_zero(self):
        r = good(); r["checks"].append(dict(r["checks"][0], exit_code=1))
        self.assertTrue(any("exit_code == 0" in e for e in validate(r)))
        r["verdict"] = "rejected"
        self.assertEqual(validate(r), [])

    def test_missing_and_unknown_fields(self):
        r = good(); del r["model"]; r["extra"] = 1
        errs = validate(r)
        self.assertTrue(any(e.startswith("model:") for e in errs))
        self.assertTrue(any(e.startswith("extra:") for e in errs))

    def test_bad_types(self):
        for mut in (lambda r: r.update(verdict="ok"),
                    lambda r: r.update(inputs_sha256="xyz"),
                    lambda r: r.update(created_at="hier"),
                    lambda r: r.update(cost={"usd": -1, "tokens": None}),
                    lambda r: r["checks"][0].update(exit_code=True),
                    lambda r: r["checks"][0].update(output_sha256=H.upper())):
            r = good(); mut(r)
            self.assertTrue(validate(r), copy.deepcopy(r))
        self.assertTrue(validate([]))

    def test_timestamp_requires_explicit_timezone_and_valid_clock(self):
        for stamp in ("2026-12-10", "2026-12-10T10:00:00",
                      "2026-12-10 10:00:00Z", "2026-12-10T10:00:00+01:99",
                      "2026-02-30T10:00:00Z", "2026-12-10T10:00:00Z\n"):
            with self.subTest(stamp=stamp):
                self.assertTrue(any(e.startswith("created_at:") for e in
                                    validate(dict(good(), created_at=stamp))))
        for stamp in ("2026-12-10T10:00:00Z", "2026-12-10t10:00:00z",
                      "2026-12-10T10:00:00.123456789-05:00"):
            with self.subTest(stamp=stamp):
                self.assertEqual(validate(dict(good(), created_at=stamp)), [])

    def test_cost_rejects_non_finite_floats(self):
        for usd in (float("inf"), float("-inf"), float("nan")):
            with self.subTest(usd=usd):
                r = good()
                r["cost"]["usd"] = usd
                self.assertTrue(any(e.startswith("cost.usd:") for e in validate(r)))
        r = good()
        r["cost"]["usd"] = 10**400
        self.assertEqual(validate(r), [])

    def test_hashes_reject_terminal_newline(self):
        for field in ("inputs_sha256", "diff_sha256", "output_sha256"):
            with self.subTest(field=field):
                r = good()
                target = r["checks"][0] if field == "output_sha256" else r
                target[field] = H + "\n"
                self.assertTrue(any(field in e for e in validate(r)))

    def test_schema_file_is_valid_json_and_aligned(self):
        schema = json.loads((Path(__file__).resolve().parent.parent / "schemas" / "receipt.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
        from receipt import REQUIRED
        self.assertEqual(sorted(schema["required"]), sorted(REQUIRED))
        self.assertEqual(schema["properties"]["verdict"]["enum"], ["pending", "verified", "rejected"])


if __name__ == "__main__":
    unittest.main()
