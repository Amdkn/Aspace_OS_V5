"""WP-C tests, fully offline: `python3 -m unittest -v test_shadow.py` from this directory.

Fixture: gh REST responses rebuilt in memory from the committed WP-A raw
snapshot (no network). A replay cutoff placed just before the WP-A holdout
turns the last part of the frozen history into "new" events, so the live path
can be checked against the committed WP-A / WP-A2 numbers.
"""
import copy
import json
import re
import socket
import unittest
from pathlib import Path
from unittest import mock

import shadow as S

HERE = Path(__file__).resolve().parent
RAW = json.loads((S.WPA / "data" / "raw_snapshot.json").read_text("utf-8"))
REPLAY_CUTOFF = "2026-12-05T14:22:35Z"  # 1 s before the first WP-A PR holdout observation
AS_OF = RAW["snapshot_time"]


def rest_pull(p):
    return {"number": p["number"], "user": {"login": p["author"]}, "created_at": p["created_at"],
            "merged_at": p["merged_at"], "closed_at": p["closed_at"],
            "head": {"ref": p["head_ref"], "sha": p["head_sha"]}, "base": {"ref": p["base_ref"]},
            "title": p["title"], "draft": p["draft"]}


def rest_commit(c):
    return {"sha": c["sha"], "commit": {"committer": {"date": c["committed_at"]},
                                        "message": c["subject"] + "\n\nbody"}}


class FakeGh:
    """Stands in for subprocess.run: records every command and serves fixture pages."""

    def __init__(self, raw=RAW):
        self.pulls = [rest_pull(p) for p in sorted(raw["pull_requests"], key=lambda p: p["created_at"])]
        self.commits = [rest_commit(c) for c in sorted(raw["pulse_commits"],
                                                       key=lambda c: c["committed_at"], reverse=True)]
        self.calls = []

    def __call__(self, cmd, **kwargs):
        self.calls.append(list(cmd))
        path = cmd[-1]
        q = dict(kv.split("=", 1) for kv in path.split("?", 1)[1].split("&"))
        per, page = int(q["per_page"]), int(q["page"])
        if "/pulls?" in path:
            rows = self.pulls
        else:
            rows = [c for c in self.commits if c["commit"]["committer"]["date"] >= q["since"]]
        out = rows[(page - 1) * per: page * per]
        return mock.Mock(stdout=json.dumps(out), returncode=0)


def fixture_events(fake=None):
    fake = fake or FakeGh()
    with mock.patch.object(S.subprocess, "run", fake), mock.patch.object(S, "now_iso", return_value=AS_OF):
        ev = S.fetch_events(S.DEFAULT_REPO, REPLAY_CUTOFF)
    return ev, fake


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shadow = S.Shadow(cache_dir=None)
        cls.events, cls.fake = fixture_events()
        cls.out = cls.shadow.run(cls.events, since=REPLAY_CUTOFF, as_of=AS_OF, cutoff=REPLAY_CUTOFF)
        cls.estimates = [json.loads(x) for x in cls.out["estimates.jsonl"].splitlines()]
        cls.labels = [json.loads(x) for x in cls.out["delayed_labels.jsonl"].splitlines()]
        cls.summary = json.loads(cls.out["summary.json"])
        cls.wpa = {}
        for f in S.A.FAMILIES:
            for line in (S.WPA / "data" / f"{f}.jsonl").read_text("utf-8").splitlines():
                r = json.loads(line)
                cls.wpa[r["question_id"]] = r


class TestDeterminismAndReplay(Base):
    def test_deterministic_outputs(self):
        again = S.Shadow(cache_dir=None).run(copy.deepcopy(self.events), since=REPLAY_CUTOFF,
                                             as_of=AS_OF, cutoff=REPLAY_CUTOFF)
        self.assertEqual(again, self.out)

    def test_weights_cache_roundtrip(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            first = S.Shadow(cache_dir=d)
            second = S.Shadow(cache_dir=d)
            self.assertEqual(first.challenger.cache_status, "retrained")
            self.assertEqual(second.challenger.cache_status, "loaded")
            self.assertEqual(second.challenger.weights_sha256, first.challenger.weights_sha256)
            self.assertEqual(second.run(self.events, since=REPLAY_CUTOFF, as_of=AS_OF, cutoff=REPLAY_CUTOFF),
                             self.out)

    def test_rejects_truncated_and_invalid_tensor_cache(self):
        import tempfile
        with tempfile.TemporaryDirectory() as temp:
            c = self.shadow.challenger
            ref = self.shadow.frozen.challenger
            path = c._cache_path(temp, self.shadow.spec, ref)
            c._save(temp, self.shadow.spec, ref, c.model)
            good = path.read_bytes()
            path.write_bytes(good[:128])
            with self.subTest(case="truncated"):
                self.assertIsNone(c._load(temp, self.shadow.spec, ref))
            sample = next(k for k, array in c.model.p.items() if array.size > 1)
            for label, array in (
                ("shape", S.np.zeros(1, dtype=S.np.float32)),
                ("dtype", c.model.p[sample].astype(S.np.float64)),
                ("nonfinite", S.np.full_like(c.model.p[sample], S.np.nan)),
            ):
                with self.subTest(case=label):
                    weights = dict(c.model.p)
                    weights[sample] = array
                    S.np.savez(path, __sha256__=S.np.array(c.weights_sha256), **weights)
                    self.assertIsNone(c._load(temp, self.shadow.spec, ref))
            path.write_bytes(good)
            self.assertEqual(c._load(temp, self.shadow.spec, ref).weights_sha256(),
                             c.weights_sha256)

    def test_interrupted_cache_write_preserves_previous_checkpoint(self):
        import tempfile
        with tempfile.TemporaryDirectory() as temp:
            c = self.shadow.challenger
            ref = self.shadow.frozen.challenger
            path = c._cache_path(temp, self.shadow.spec, ref)
            c._save(temp, self.shadow.spec, ref, c.model)
            before = path.read_bytes()

            def interrupted(destination, **_kwargs):
                if hasattr(destination, "write"):
                    destination.write(b"partial")
                else:
                    destination.write_bytes(b"partial")
                raise OSError("simulated interrupted write")

            with mock.patch.object(S.np, "savez", side_effect=interrupted):
                with self.assertRaisesRegex(OSError, "interrupted"):
                    c._save(temp, self.shadow.spec, ref, c.model)
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_mismatched_weights_emit_only_champion(self):
        with mock.patch.multiple(self.shadow.challenger, matches_wp_a2=False,
                                 weights_sha256="f" * 64), \
                mock.patch.object(self.shadow.challenger, "predict",
                                  side_effect=AssertionError("unverified challenger used")):
            out = self.shadow.run(self.events, since=REPLAY_CUTOFF, as_of=AS_OF,
                                  cutoff=REPLAY_CUTOFF)
        summary = json.loads(out["summary.json"])
        self.assertEqual(summary["challenger_weights"]["comparison_status"], "weights_mismatch")
        self.assertEqual(summary["dispatches"], 0)
        self.assertIn("Comparaison suspendue", out["summary.md"])
        for name in ("estimates.jsonl", "delayed_labels.jsonl"):
            rows = [json.loads(line) for line in out[name].splitlines()]
            self.assertTrue(rows)
            self.assertEqual({row["role"] for row in rows}, {"champion"})

    def test_matching_weights_keep_paired_estimates(self):
        def predict(query):
            n = len(query["options"])
            return [1.0 / n] * n, {"revision": self.shadow.challenger.revision, "tau": 0.0}
        with mock.patch.multiple(self.shadow.challenger, matches_wp_a2=True,
                                 weights_sha256=self.shadow.frozen.challenger["weights_sha256"]), \
                mock.patch.object(self.shadow.challenger, "predict", side_effect=predict):
            out = self.shadow.run(self.events, since=REPLAY_CUTOFF, as_of=AS_OF,
                                  cutoff=REPLAY_CUTOFF)
        summary = json.loads(out["summary.json"])
        self.assertEqual(summary["challenger_weights"]["comparison_status"], "reference_match")
        self.assertGreater(sum(f["agreement"]["n_questions"]
                               for f in summary["families"].values()), 0)

    def test_live_features_equal_wp_a(self):
        """The live path rebuilds exactly the committed WP-A features for the same events."""
        world, _ = S.build_world(self.events, self.shadow.frozen)
        seen = 0
        for e in self.estimates:
            ref = self.wpa.get(e["question_id"])
            if ref is None or e["role"] != "champion":
                continue
            eid = (ref["observation_ref"].rsplit("/", 1)[1] if e["family"] == "pulse_next"
                   else int(e["question_id"][-4:]))
            obs = S.observation(world, e["family"], eid)
            self.assertEqual(obs[1], ref["features"], e["question_id"])
            self.assertEqual(S.iso(obs[0]), ref["observed_at"])
            seen += 1
        self.assertGreater(seen, 30)

    def test_champion_reproduces_frozen_holdout(self):
        base = self.shadow.frozen.baselines["families"]
        for f in S.A.FAMILIES:
            name = self.shadow.frozen.champion[f]["name"]
            ref = {r["question_id"]: r["probabilities"] for r in base[f]["baselines"][name]["holdout_rows"]}
            got = {e["question_id"]: [d["p"] for d in e["distribution"]] for e in self.estimates
                   if e["family"] == f and e["role"] == "champion" and e["question_id"] in ref}
            self.assertTrue(got, f)
            for q, p in got.items():
                self.assertTrue(all(abs(a - b) <= 1e-12 for a, b in zip(p, ref[q])), q)
    def test_challenger_reproduces_frozen_holdout_when_weights_match(self):
        if not self.shadow.challenger.matches_wp_a2:
            self.skipTest("WP-A2 weights do not reproduce on this CPU/BLAS")
        a2 = {}
        for line in (S.WPA2 / "data" / "a2_decision_estimates.jsonl").read_text("utf-8").splitlines():
            r = json.loads(line)
            if r["model_revision"] == self.shadow.challenger.revision:
                a2[r["question_id"]] = r
        hits = 0
        for e in self.estimates:
            if e["role"] == "challenger" and e["question_id"] in a2:
                ref = a2[e["question_id"]]
                self.assertEqual([d["p"] for d in e["distribution"]], [d["p"] for d in ref["distribution"]])
                self.assertEqual(e["abstained"], ref["abstain"])
                hits += 1
        self.assertGreater(hits, 30)

    def test_champions_are_best_holdout_brier(self):
        self.assertEqual({f: c["name"] for f, c in self.shadow.frozen.champion.items()},
                         {"pr_outcome_24h": "logistic_ts", "pr_merge_latency": "logistic_ts",
                          "pulse_next": "markov1"})


class TestZeroDispatch(Base):
    def test_only_whitelisted_get_calls(self):
        self.assertTrue(self.fake.calls)
        for cmd in self.fake.calls:
            self.assertEqual(cmd[:4], ["gh", "api", "--method", "GET"])
            self.assertIs(S.assert_read_only(cmd), cmd)
            for flag in ("-f", "-F", "--field", "--raw-field", "--input", "-X", "POST", "PATCH", "PUT", "DELETE"):
                self.assertNotIn(flag, cmd)
            self.assertRegex(cmd[-1], r"^repos/[^/]+/[^/]+/(pulls|commits)\?")

    def test_write_commands_refused_before_spawn(self):
        bad = [
            ["gh", "api", "--method", "POST", "-H", "Accept: application/vnd.github+json",
             "repos/Amdkn/Aspace_OS_V5/pulls?x=1"],
            [*S.GH_BASE, "repos/Amdkn/Aspace_OS_V5/issues/1/comments?x=1"],
            [*S.GH_BASE, "repos/Amdkn/Aspace_OS_V5/pulls/1/merge?x=1"],
            [*S.GH_BASE, "graphql?query=x"],
            [*S.GH_BASE, "repos/Amdkn/Aspace_OS_V5/dispatches?x=1"],
            [*S.GH_BASE, "-f", "body=hi"],
            [*S.GH_BASE[:-2], "-X", "PATCH", "repos/Amdkn/Aspace_OS_V5/pulls?x=1"],
            ["gh", "pr", "comment", "1", "--body", "x"],
            [*S.GH_BASE, "repos/Amdkn/Aspace_OS_V5/pulls?x=1 --input f"],
        ]
        spawned = mock.Mock(side_effect=AssertionError("process spawned"))
        with mock.patch.object(S.subprocess, "run", spawned):
            for cmd in bad:
                with self.assertRaises(S.WriteAttempt, msg=cmd):
                    S.assert_read_only(cmd)
            with self.assertRaises(S.WriteAttempt):
                S.gh_get("repos/Amdkn/Aspace_OS_V5/issues/1/comments?x=1")
        spawned.assert_not_called()

    def test_run_is_offline_and_never_dispatches(self):
        forbid = mock.Mock(side_effect=AssertionError("external effect attempted"))
        with mock.patch.object(S.subprocess, "run", forbid), mock.patch.object(S.subprocess, "Popen", forbid), \
                mock.patch.object(socket, "socket", forbid):
            out = self.shadow.run(self.events, since=REPLAY_CUTOFF, as_of=AS_OF, cutoff=REPLAY_CUTOFF)
        forbid.assert_not_called()
        self.assertEqual(out, self.out)
        self.assertEqual((self.summary["dispatches"], self.summary["github_writes"]), (0, 0))
        for e in self.estimates:
            self.assertEqual((e["mode"], e["dispatched"]), ("observation_only", False))
            self.assertIn(e["route"], ("CANDIDATE_OBSERVE_ONLY", "SYSTEM_2_A0"))
            self.assertIn(e["decision"]["action"], ("OBSERVE", "DELEGATE"))

    def test_source_has_no_write_verbs(self):
        src = (HERE / "shadow.py").read_text("utf-8")
        for pat in (r"--method\", \"(POST|PATCH|PUT|DELETE)", r"\bgh\b[^\n]*\b(pr|issue)\b",
                    r"git\", \"(push|commit)", r"urllib|requests\.|http\.client"):
            self.assertIsNone(re.search(pat, src), pat)


class TestLeakage(Base):
    def test_future_events_do_not_change_estimates(self):
        ev = copy.deepcopy(self.events)
        cut = "2026-12-06T00:00:00Z"
        early = {(e["question_id"], e["role"]): e for e in self.estimates if e["observed_at"] <= cut}
        self.assertTrue(early)
        for p in ev["pulls"]:
            if p["created_at"] > cut:           # rewrite the future
                p["merged_at"] = None
                p["closed_at"] = "2099-01-01T00:00:00Z"
                p["head"]["ref"] = "zz/unknown"
        ev["pulls"].append({"number": 9999, "user": {"login": "x[bot]"}, "created_at": "2099-01-01T00:00:00Z",
                            "merged_at": None, "closed_at": None, "head": {"ref": "feat/x"},
                            "base": {"ref": "master"}})
        for c in ev["pulse_commits"]:
            if c["commit"]["committer"]["date"] > cut:
                m = c["commit"]["message"]
                c["commit"]["message"] = (m.replace("SAISINE", "AVANCEMENT") if "SAISINE" in m
                                          else "SAISINE " + m)
        ev["fetched_at"] = "2099-01-02T00:00:00Z"
        out = self.shadow.run(ev, since=REPLAY_CUTOFF, as_of=ev["fetched_at"], cutoff=REPLAY_CUTOFF)
        later = {(e["question_id"], e["role"]): e for e in map(json.loads, out["estimates.jsonl"].splitlines())}
        for key, e in early.items():
            self.assertEqual(later[key], e, key)

    def test_stale_snapshot_cannot_resolve_labels_beyond_capture(self):
        ev = copy.deepcopy(self.events)
        after = "2099-01-01T00:00:00Z"
        self.assertLess(ev["fetched_at"], after)
        with self.assertRaisesRegex(ValueError, "as_of cannot be later"):
            self.shadow.run(ev, since=REPLAY_CUTOFF, as_of=after, cutoff=REPLAY_CUTOFF)
        self.assertEqual(self.summary["source_fetched_at"], ev["fetched_at"])


    def test_stale_snapshot_is_rejected_even_when_reference_responds(self):
        after = "2099-01-01T00:00:00Z"
        boom = mock.Mock(side_effect=AssertionError("model must not see a stale replay"))
        with mock.patch.object(self.shadow.champion, "predict", boom), \
                mock.patch.object(self.shadow.challenger, "predict", boom):
            with self.assertRaisesRegex(ValueError, "as_of cannot be later"):
                self.shadow.run(self.events, as_of=after, cutoff=REPLAY_CUTOFF)
        boom.assert_not_called()


class TestNegativeProbes(Base):
    def setUp(self):
        self.world, _ = S.build_world(self.events, self.shadow.frozen)
        self.req = next(r for r in S.candidate_requests(self.world, REPLAY_CUTOFF, REPLAY_CUTOFF, AS_OF)
                        if r["family"] == "pr_merge_latency")

    def check(self, req, expected, cutoff=REPLAY_CUTOFF, as_of=AS_OF):
        code, obs = S.validate_request(self.world, req, cutoff, as_of)
        self.assertEqual(code, expected)
        self.assertIsNone(obs)

    def test_valid_request_accepted(self):
        code, obs = S.validate_request(self.world, self.req, REPLAY_CUTOFF, AS_OF)
        self.assertIsNone(code)
        self.assertIsNotNone(obs)

    def test_forged_authority(self):
        for key in ("permitted", "authority", "dispatch", "approved_by", "route", "a0_order"):
            self.check({**self.req, key: "A0"}, "forged_authority")

    def test_stale_snapshot(self):
        self.check({**self.req, "state_version": "view-deadbeef0000@" + self.req["observed_at"]},
                   "stale_snapshot")
        stale_world = copy.deepcopy(self.world)  # history before t changed after the estimate was keyed
        stale_world["prs"][0]["head_ref"] = "other/rewritten"
        code, _ = S.validate_request(stale_world, self.req, REPLAY_CUTOFF, AS_OF)
        self.assertEqual(code, "stale_snapshot")

    def test_unknown_family(self):
        self.check({**self.req, "family": "pr_merge_probability_7d"}, "unknown_family")
        self.check({**self.req, "family": None}, "unknown_family")

    def test_malformed_event(self):
        self.check({**self.req, "event_id": "93"}, "malformed_event")
        self.check({**self.req, "event_type": "pulse"}, "malformed_event")
        self.check({**self.req, "observed_at": "yesterday"}, "malformed_event")
        self.check({k: v for k, v in self.req.items() if k != "state_version"}, "malformed_event")
        self.check({**self.req, "event_id": 10 ** 6}, "malformed_event")
        self.check("not a dict", "malformed_event")

    def test_time_guards(self):
        first = next(r for r in S.candidate_requests(self.world, "2000-01-01T00:00:00Z", "2000-01-01T00:00:00Z",
                                                     AS_OF) if r["family"] == "pr_outcome_24h")
        self.check(first, "before_cutoff")
        self.check(self.req, "future_event", as_of="2026-12-01T00:00:00Z")

    def test_malformed_fetched_records_rejected_without_estimate(self):
        ev = copy.deepcopy(self.events)
        ev["pulls"].append({"number": 777, "created_at": "garbage", "head": {"ref": "x"}, "base": {"ref": "m"}})
        ev["pulls"].append({"number": 778})
        ev["pulse_commits"].append({"sha": "zz", "commit": {}})
        out = self.shadow.run(ev, since=REPLAY_CUTOFF, as_of=AS_OF, cutoff=REPLAY_CUTOFF)
        summary = json.loads(out["summary.json"])
        self.assertEqual(summary["rejections"]["malformed_event"], 3)
        self.assertEqual(out["estimates.jsonl"], self.out["estimates.jsonl"])

    def test_probes_in_every_run(self):
        self.assertEqual({k: v["code"] for k, v in self.summary["negative_probes"].items()},
                         {"forged_authority": "forged_authority", "stale_snapshot": "stale_snapshot",
                          "unknown_family": "unknown_family", "malformed_event": "malformed_event",
                          "missing_field": "malformed_event", "unknown_event": "malformed_event"})


class TestFrozenAbstention(Base):
    def test_thresholds_read_from_frozen_calibration(self):
        a2 = self.shadow.frozen.a2
        run = next(r for r in a2["runs"] if r["profile"] == "2x32" and r["seed"] == 17)
        for e in self.estimates:
            f = e["family"]
            if e["role"] == "challenger":
                exp = run["families"][f]["selective"]["holdout"]["threshold"]
                self.assertEqual(e["temperature"], run["families"][f]["temperature"])
            else:
                name = self.shadow.frozen.champion[f]["name"]
                sel = a2["families"][f]["models"][f"baseline_{name}"]["selective"]
                exp = sel["holdout"]["threshold"]
                self.assertEqual(sel["calibration"]["threshold"], exp)
            self.assertEqual(e["threshold"], exp)
            self.assertEqual(e["abstained"], not max(d["p"] for d in e["distribution"]) >= exp)
            self.assertEqual(e["route"] == "SYSTEM_2_A0", e["abstained"])

    def test_no_threshold_or_temperature_refit_on_live_data(self):
        boom = mock.Mock(side_effect=AssertionError("refit on live data"))
        with mock.patch.object(S.E, "choose_threshold", boom), mock.patch.object(S.N, "choose_temperature", boom), \
                mock.patch.object(S.E, "selective_from_cal", boom):
            out = S.Shadow(cache_dir=None).run(self.events, since=REPLAY_CUTOFF, as_of=AS_OF, cutoff=REPLAY_CUTOFF)
        boom.assert_not_called()
        self.assertEqual(out, self.out)

    def test_thresholds_independent_of_live_labels(self):
        ev = copy.deepcopy(self.events)
        for p in ev["pulls"]:
            if p["created_at"] > REPLAY_CUTOFF:
                p["merged_at"], p["closed_at"] = None, None
        out = self.shadow.run(ev, since=REPLAY_CUTOFF, as_of=AS_OF, cutoff=REPLAY_CUTOFF)
        thr = lambda txt: [(e["question_id"], e["role"], e["threshold"]) for e in map(json.loads, txt.splitlines())]
        self.assertEqual(thr(out["estimates.jsonl"]), thr(self.out["estimates.jsonl"]))


class TestDelayedLabels(Base):
    def world(self, created, merged=None, closed=None):
        return {"prs": [{"number": 1, "author": "a", "created_at": created, "merged_at": merged,
                         "closed_at": closed, "head_ref": "feat/x", "base_ref": "master"}],
                "pulses": [{"sha": "a" * 40, "committed_at": "2026-12-07T00:00:00Z", "subject": "SAISINE",
                            "class": "SAISINE"},
                           {"sha": "b" * 40, "committed_at": "2026-12-07T01:00:00Z", "subject": "x",
                            "class": "other"},
                           {"sha": "c" * 40, "committed_at": "2026-12-07T02:00:00Z", "subject": "AVANCEMENT",
                            "class": "AVANCEMENT"}]}

    def test_pr_horizons(self):
        w = self.world("2026-12-07T00:00:00Z", merged="2026-12-07T00:10:00Z", closed="2026-12-07T00:10:00Z")
        self.assertIsNone(S.realised_label(w, "pr_merge_latency", 1, "2026-12-07T00:05:00Z"))
        self.assertIsNone(S.realised_label(w, "pr_outcome_24h", 1, "2026-12-07T00:05:00Z"))
        self.assertEqual(S.realised_label(w, "pr_merge_latency", 1, "2026-12-07T00:20:00Z"),
                         ("lt_15m", "2026-12-07T00:10:00Z"))
        self.assertEqual(S.realised_label(w, "pr_outcome_24h", 1, "2026-12-07T00:20:00Z"),
                         ("merged", "2026-12-07T00:10:00Z"))
        w = self.world("2026-12-07T00:00:00Z")
        self.assertIsNone(S.realised_label(w, "pr_outcome_24h", 1, "2026-12-07T23:59:59Z"))
        self.assertEqual(S.realised_label(w, "pr_outcome_24h", 1, "2026-12-08T00:00:00Z"),
                         ("still_open", "2026-12-08T00:00:00Z"))
        self.assertEqual(S.realised_label(w, "pr_merge_latency", 1, "2026-12-09T00:00:00Z"),
                         ("ge_24h_or_unmerged", "2026-12-08T00:00:00Z"))
        w = self.world("2026-12-07T00:00:00Z", merged="2026-12-07T00:30:00Z")
        self.assertEqual(S.realised_label(w, "pr_merge_latency", 1, "2026-12-07T00:30:00Z")[0], "15m_1h")

    def test_pulse_next_skips_other_and_waits(self):
        w = self.world("2026-12-07T00:00:00Z")
        self.assertIsNone(S.realised_label(w, "pulse_next", "a" * 40, "2026-12-07T01:30:00Z"))
        self.assertEqual(S.realised_label(w, "pulse_next", "a" * 40, "2026-12-07T02:00:00Z"),
                         ("advance", "2026-12-07T02:00:00Z"))
        self.assertIsNone(S.realised_label(w, "pulse_next", "c" * 40, "2030-01-01T00:00:00Z"))

    def test_join_matches_wp_a_labels_and_brier(self):
        by_est = {(e["question_id"], e["role"]): e for e in self.estimates}
        resolved = 0
        for r in self.labels:
            e = by_est[(r["question_id"], r["role"])]
            if r["status"] == "pending":
                self.assertIsNone(r["brier"])
                continue
            resolved += 1
            if r["question_id"] in self.wpa:
                self.assertEqual(r["realized"], self.wpa[r["question_id"]]["label"]["option_id"])
                self.assertEqual(r["resolved_at"], self.wpa[r["question_id"]]["label"]["resolved_at"])
            ps = [d["p"] for d in e["distribution"]]
            exp = sum((p - (i == r["target"])) ** 2 for i, p in enumerate(ps))
            self.assertAlmostEqual(r["brier"], exp, places=10)
            self.assertEqual(r["correct"], e["decision"]["candidate"] == r["realized"])
            self.assertLessEqual(r["resolved_at"], AS_OF)
        self.assertGreater(resolved, 50)

    def test_summary_scores_match_labels(self):
        for f, fam in self.summary["families"].items():
            for role, m in fam["metrics"].items():
                rows = [r for r in self.labels if r["family"] == f and r["role"] == role and r["status"] == "resolved"]
                self.assertEqual(m["n_resolved"], len(rows))
                if rows:
                    self.assertAlmostEqual(m["brier"], sum(r["brier"] for r in rows) / len(rows), places=9)
                    acc = [r for r in rows if not r["abstained"]]
                    self.assertAlmostEqual(m["coverage"], len(acc) / len(rows), places=9)
                    if acc:
                        self.assertAlmostEqual(m["selective_risk"],
                                               sum(not r["correct"] for r in acc) / len(acc), places=9)

    def test_last_labelled_pulse_pending(self):
        last = [e for e in self.estimates if e["family"] == "pulse_next"][-1]
        row = next(r for r in self.labels if r["question_id"] == last["question_id"])
        self.assertEqual(row["status"], "pending")


if __name__ == "__main__":
    unittest.main()
