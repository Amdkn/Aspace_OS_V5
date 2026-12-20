"""WP-B Oracle A0 tests (unittest, offline). All data here is SYNTHETIC."""
from __future__ import annotations

import contextlib
import copy
import io
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(1, str(HERE / "tests"))

import evaluate as E  # noqa: E402
import import_oracle as IO  # noqa: E402
import predict as P  # noqa: E402
import synthetic_fixture as S  # noqa: E402

FIX = HERE / "tests" / "fixtures"
FAR = IO.parse_week("2099-12-31")
SCHEMA = IO.load_schema()


def labels_from(doc, include_health=False, as_of=FAR):
    records, src = IO.read_mcp_json(json.dumps(doc), SCHEMA)
    return IO.build_labels(records, SCHEMA, as_of=as_of, include_health=include_health,
                           source={"format": "json", "synthetic": True})


def run_cli(fn, argv):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = fn(argv)
    return code, buf.getvalue()


class TestSchema(unittest.TestCase):
    def test_questions_stable_and_typed(self):
        qs = SCHEMA["questions"]
        self.assertEqual([q["code"] for q in qs], [f"Q{i:02d}" for i in range(1, 11)])
        self.assertEqual(len({q["question_id"] for q in qs}), 10)
        self.assertTrue(all(q["kind"] in ("choice", "ordinal", "binary") for q in qs))
        self.assertEqual([q["code"] for q in qs if q["health"]], ["Q02", "Q03"])
        for q in qs:
            ids = [o["id"] for o in q["options"]]
            self.assertEqual(len(ids), len(set(ids)))
            self.assertTrue(all(i.isascii() and i == i.lower() for i in ids))
        self.assertNotIn("fldRcrHnGBcv0mOWb", {q["field_id"] for q in qs})


class TestImporter(unittest.TestCase):
    def test_accepts_mcp_json_and_csv_identically(self):
        a_rec, a_src = IO.read_export(FIX / "synthetic_mcp_export.json", SCHEMA)
        b_rec, b_src = IO.read_export(FIX / "synthetic_export.csv", SCHEMA)
        self.assertEqual((a_src["format"], b_src["format"]), ("json", "csv"))
        self.assertTrue(a_src["synthetic"] and b_src["synthetic"])
        la, _ = IO.build_labels(a_rec, SCHEMA, as_of=FAR, source=a_src)
        lb, _ = IO.build_labels(b_rec, SCHEMA, as_of=FAR, source=b_src)
        strip = lambda ls: [(r["week"], r["code"], r["label"], r["provenance"]["record_id"]) for r in ls]  # noqa: E731
        self.assertEqual(strip(la), strip(lb))
        self.assertEqual(len(la), 3 * 8)  # 3 weeks x 8 non-health questions

    def test_import_report_distinguishes_session_dates_from_calendar_weeks(self):
        doc, _ = S.generate(n_weeks=3)
        field = SCHEMA["source"]["week_field"]["field_id"]
        # Sunday / Monday boundary; Monday and Wednesday share a calendar week.
        for record, day in zip(doc["records"], ["2026-11-01", "2026-11-02", "2026-11-04"]):
            record["cellValuesByFieldId"][field] = day
        labels, report = labels_from(doc)
        self.assertEqual(report["weeks"], 3)  # legacy consumers
        self.assertEqual(report["distinct_session_dates"], 3)
        self.assertEqual(report["distinct_ny_calendar_weeks"], 2)
        self.assertEqual(len(labels), 24)

    def test_plain_string_select_and_rest_shape_accepted(self):
        doc, _ = S.generate(n_weeks=1)
        rec = doc["records"][0]
        fields = {}
        for q in SCHEMA["questions"]:
            v = rec["cellValuesByFieldId"][q["field_id"]]
            fields[q["field_name"]] = v["name"] if isinstance(v, dict) else v
        fields["Semaine"] = "2025-01-05"
        labels, _ = labels_from({"records": [{"id": "recSYNTH000000099", "fields": fields}]})
        self.assertEqual(len(labels), 8)

    def _refused(self, doc):
        records, _ = IO.read_mcp_json(json.dumps(doc), SCHEMA)
        with self.assertRaises(IO.ImportRefused) as cm:
            IO.build_labels(records, SCHEMA, as_of=IO.parse_week("2025-06-01"))
        return cm.exception.problems

    def test_rejects_unknown_choice(self):
        doc, _ = S.generate(n_weeks=2)
        doc["records"][1]["cellValuesByFieldId"]["fldiqlyPtUOW95sAC"] = {"id": "selXXXXXXXXXXXXXX", "name": "LD09 ?"}
        self.assertTrue(any("unknown choice" in p for p in self._refused(doc)))

    def test_rejects_mismatched_choice_id_and_bad_rating(self):
        doc, _ = S.generate(n_weeks=2)
        cells = doc["records"][0]["cellValuesByFieldId"]
        cells["fldiqlyPtUOW95sAC"] = {"id": "selchpOVgNIeYtFRw", "name": "LD01 Carrière & Business"}
        cells["fldLgnFSzl4RCaur7"] = 6
        problems = self._refused(doc)
        self.assertTrue(any("does not match" in p for p in problems))
        self.assertTrue(any("Q04" in p for p in problems))

    def test_rejects_unknown_choice_in_csv(self):
        text = (FIX / "synthetic_export.csv").read_text("utf-8").replace("Rien,", "Tout,", 1)
        records, _ = IO.read_csv(text, SCHEMA)
        with self.assertRaises(IO.ImportRefused):
            IO.build_labels(records, SCHEMA, as_of=FAR)

    def test_rejects_future_and_malformed_dates(self):
        doc, _ = S.generate(n_weeks=2)
        doc["records"][0]["cellValuesByFieldId"]["fldjZtII9iDXkDzcR"] = "2025-07-06"
        doc["records"][1]["cellValuesByFieldId"]["fldjZtII9iDXkDzcR"] = "12/01/2025"
        problems = self._refused(doc)
        self.assertTrue(any("future week" in p for p in problems))
        self.assertTrue(any("not ISO" in p for p in problems))

    def test_refusal_writes_nothing(self):
        doc, _ = S.generate(n_weeks=2)
        doc["records"][0]["cellValuesByFieldId"]["fldjZtII9iDXkDzcR"] = "2099-01-04"
        with tempfile.TemporaryDirectory() as d:
            src, out = Path(d) / "x.json", Path(d) / "labels.jsonl"
            src.write_text(json.dumps(doc), "utf-8")
            code, _ = run_cli(IO.main, ["--input", str(src), "--out", str(out), "--as-of", "2026-12-06"])
            self.assertEqual(code, 2)
            self.assertFalse(out.exists())

    def test_free_text_and_health_excluded_by_default(self):
        doc, _ = S.generate(n_weeks=4)
        with tempfile.TemporaryDirectory() as d:
            src, out = Path(d) / "x.json", Path(d) / "labels.jsonl"
            src.write_text(json.dumps(doc), "utf-8")
            code, report = run_cli(IO.main, ["--input", str(src), "--out", str(out), "--as-of", "2026-12-06"])
            self.assertEqual(code, 0)
            text = out.read_text("utf-8")
            self.assertNotIn(S.CANARY, text)
            self.assertNotIn(S.CANARY, report)
            self.assertNotIn("fldRcrHnGBcv0mOWb", text)
            codes = {json.loads(x)["code"] for x in text.splitlines()}
            self.assertNotIn("Q02", codes)
            self.assertNotIn("Q03", codes)
            code, _ = run_cli(IO.main, ["--input", str(src), "--out", str(out), "--as-of", "2026-12-06",
                                        "--include-health"])
            codes = {json.loads(x)["code"] for x in out.read_text("utf-8").splitlines()}
            self.assertTrue({"Q02", "Q03"} <= codes)
            self.assertNotIn(S.CANARY, out.read_text("utf-8"))

    def test_synthetic_never_written_to_data(self):
        code, out = run_cli(IO.main, ["--input", str(FIX / "synthetic_mcp_export.json"), "--as-of", "2026-12-06"])
        self.assertEqual(code, 2)
        self.assertIn("synthetic", out)
        self.assertFalse(IO.DEFAULT_OUT.exists() and "recSYNTH" in IO.DEFAULT_OUT.read_text("utf-8"))

    def test_duplicate_weeks_keep_latest_and_report(self):
        doc, _ = S.generate(n_weeks=2)
        dup = copy.deepcopy(doc["records"][0])
        dup["id"] = "recSYNTH000000050"
        dup["createdTime"] = "2025-01-06T09:00:00.000Z"  # later than the original
        dup["cellValuesByFieldId"]["fldBe4uDHiooNnmgu"] = {"id": "sel6Op5t7e13HqYHk", "name": "Non"}
        doc["records"].insert(0, dup)  # appears FIRST but is the latest
        labels, report = labels_from(doc)
        self.assertEqual(report["duplicates"][0]["kept"], "recSYNTH000000050")
        self.assertEqual(report["duplicates"][0]["dropped"], ["recSYNTH000000000"])
        q10 = [r for r in labels if r["week"] == "2025-01-05" and r["code"] == "Q10"][0]
        self.assertEqual(q10["label"]["option_id"], "non")

    def test_label_record_shape(self):
        labels, _ = labels_from(S.generate(n_weeks=1)[0])
        r = labels[0]
        self.assertEqual(r["schema_version"], SCHEMA["schema"])
        self.assertEqual(r["provenance"]["table_id"], "tblBp6UzI6FxstkvS")
        self.assertTrue(r["provenance"]["record_id"].startswith("rec"))
        self.assertTrue(r["synthetic"])


class TestPredict(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc, cls.ctx = S.generate(n_weeks=14)
        cls.labels, _ = labels_from(cls.doc)
        cls.weeks = sorted({r["week"] for r in cls.labels})

    def provider(self, ctx=None):
        return P.ContextProvider(ctx if ctx is not None else self.ctx, use_git=False)

    def test_insufficient_data_always_asks_a0(self):
        t = self.weeks[5]
        sug = P.predict_week(SCHEMA, self.labels, t, self.provider())
        self.assertEqual(sug["status"], "insufficient_data")
        self.assertEqual(sug["n_history_weeks"], 5)
        self.assertEqual(sug["nano"]["status"], "not trained")
        for e in sug["estimates"]:
            self.assertTrue(e["abstain"])
            self.assertEqual(e["route"], "ASK_A0")
            self.assertEqual(e["threshold"], "inf")
            self.assertNotIn("nano_2x32", e["models"])

    def test_eight_sessions_over_three_weeks_do_not_enable_nano(self):
        days = ["2026-11-09", "2026-11-11", "2026-11-13", "2026-11-17",
                "2026-11-19", "2026-11-21", "2026-11-23", "2026-11-25"]
        labels = [{**r, "week": days[self.weeks.index(r["week"])]}
                  for r in self.labels if r["week"] in self.weeks[:8]]
        sug = P.predict_week(SCHEMA, labels, "2026-11-30", self.provider())
        self.assertEqual(sug["n_history_sessions"], 8)
        self.assertEqual(sug["n_history_weeks"], 3)
        self.assertEqual(sug["status"], "insufficient_data")
        self.assertTrue(all(e["abstain"] and "nano_2x32" not in e["models"]
                            for e in sug["estimates"]))

    def test_week_split_and_evaluation_exclude_target_week_labels(self):
        import datetime as dt
        base = dt.date(2026, 9, 7)
        pairs = [[(base + dt.timedelta(weeks=w, days=d)).isoformat() for d in (0, 2)]
                 for w in range(9)]
        seeds = {w: [r for r in self.labels if r["week"] == w] for w in self.weeks[:9]}
        labels = [{**r, "week": day} for pair, w in zip(pairs, self.weeks)
                  for day in pair for r in seeds[w]]
        prediction = P.predict_week(SCHEMA, labels, pairs[8][1], self.provider())
        split = prediction["split"]
        self.assertEqual(prediction["n_history_sessions"], 17)
        self.assertEqual(prediction["n_history_weeks"], 8)
        self.assertEqual(split["train_week_starts"], [pair[0] for pair in pairs[:6]])
        self.assertEqual(split["calibration_week_starts"], [pair[0] for pair in pairs[6:8]])
        self.assertEqual(set(split["calibration_weeks"]), set(sum(pairs[6:8], [])))
        mutated = [{**r, "label": {**r["label"], "target": 1 - r["label"]["target"]}}
                   if r["week"] == pairs[8][0] and r["label"]["target"] in (0, 1)
                   else r for r in labels]
        def target_rows(data):
            return [r for r in E.walk_forward(SCHEMA, data, self.provider())
                    if r["week"] == pairs[8][1]]
        self.assertTrue(target_rows(labels))
        self.assertEqual(target_rows(labels), target_rows(mutated))

    def test_enough_weeks_trains_nano_and_valid_estimates(self):
        t = self.weeks[10]
        sug = P.predict_week(SCHEMA, self.labels, t, self.provider())
        self.assertEqual(sug["status"], "ok")
        self.assertTrue(sug["nano"]["revision"].startswith("wp_b.nano_decision.2x32.seed17@"))
        self.assertEqual(len(sug["split"]["calibration_weeks"]), 2)
        for e, q in zip(sug["estimates"], SCHEMA["questions"]):
            self.assertEqual([d["id"] for d in e["distribution"]], [o["id"] for o in q["options"]])
            self.assertAlmostEqual(sum(d["p"] for d in e["distribution"]), 1.0, places=9)
            self.assertTrue(all(math.isfinite(d["p"]) and 0 <= d["p"] <= 1 for d in e["distribution"]))
            self.assertFalse(e["dispatched"])
            if not q["health"]:
                self.assertIn("nano_2x32", e["models"])

    def test_no_look_ahead(self):
        """Prediction for week t is unchanged when weeks >= t are rewritten."""
        for idx in (4, 10):
            t = self.weeks[idx]
            before = P.predict_week(SCHEMA, self.labels, t, self.provider())
            future = copy.deepcopy(self.labels)
            for r in future:
                if r["week"] >= t:
                    r["label"]["target"] = 0
                    r["label"]["option_id"] = "rewritten"
            future.append({**copy.deepcopy(future[-1]), "week": "2099-01-04"})
            ctx = copy.deepcopy(self.ctx)
            for w in ctx:
                if w > t:
                    ctx[w] = {k: 999 for k in P.CONTEXT_KEYS}
            ctx["2099-01-04"] = {k: 5 for k in P.CONTEXT_KEYS}
            after = P.predict_week(SCHEMA, future, t, self.provider(ctx))
            self.assertEqual(json.dumps(before, sort_keys=True), json.dumps(after, sort_keys=True))

    def test_deterministic(self):
        t = self.weeks[12]
        a = P.predict_week(SCHEMA, self.labels, t, self.provider())
        b = P.predict_week(SCHEMA, list(reversed(self.labels)), t, self.provider())
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))

    def test_shadow_counts_only_if_before_week(self):
        summary = {"as_of": "2026-12-12T23:00:00Z", "families": {"pulse_next": {"metrics": {
            "champion": {"n_estimates": 3, "n_resolved": 2, "n_abstained_all": 1}}}}}
        self.assertEqual(P.shadow_counts(summary, "2026-12-13"),
                         {"shadow_estimates": 3, "shadow_resolved": 2, "shadow_abstained": 1})
        self.assertEqual(P.shadow_counts({**summary, "as_of": "2026-12-13T01:00:00Z"}, "2026-12-13"), {})

    def test_cli_outputs_and_markdown(self):
        with tempfile.TemporaryDirectory() as d:
            lab = Path(d) / "labels.jsonl"
            lab.write_text(IO.dumps_jsonl(self.labels), "utf-8")
            code, _ = run_cli(P.main, ["--labels", str(lab), "--week", "2025-04-13", "--no-git",
                                       "--context-log", str(Path(d) / "ctx.jsonl"), "--out", d])
            self.assertEqual(code, 0)
            sug = json.loads((Path(d) / "suggestions_2025-04-13.json").read_text("utf-8"))
            self.assertEqual(sug["n_history_weeks"], 14)
            md = (Path(d) / "suggestions_2025-04-13.md").read_text("utf-8")
            self.assertIn("Amadeus suggère, A0 confirme", md)
            self.assertEqual(md.count("\n| Q0") + md.count("\n| Q1"), 10)
            self.assertNotIn(S.CANARY, md + json.dumps(sug))


class TestEvaluate(unittest.TestCase):
    def test_zero_real_weeks(self):
        with tempfile.TemporaryDirectory() as d:
            code, out = run_cli(E.main, ["--labels", str(Path(d) / "none.jsonl"), "--no-git"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["status"], "no_real_weeks")

    def test_synthetic_walk_forward_and_crosscheck(self):
        labels, ctx = E.synthetic_labels(12)
        prov = P.ContextProvider(ctx, use_git=False)
        rows = E.walk_forward(SCHEMA, labels, prov)
        res = E.summarise(SCHEMA, rows, True, P.MIN_WEEKS)
        self.assertTrue(res["synthetic"])
        self.assertIn("SYNTHETIC", res["data_note"])
        self.assertEqual(res["n_eval_weeks"], 11)
        self.assertEqual(res["n_weeks_with_nano"], 4)
        self.assertIn(res["decision_eval_crosscheck"]["status"], ("PASS", "SKIPPED"))
        sel = res["questions"]["Q01"]["selective"]
        self.assertEqual(sel["n"], 11)
        # the first 7 eval weeks have < 8 history weeks: always abstain
        early = [r for r in rows if r["model"] == "champion" and r["status"] == "insufficient_data"]
        self.assertTrue(early and all(r["abstain"] for r in early))
        res2 = E.summarise(SCHEMA, E.walk_forward(SCHEMA, labels, prov), True, P.MIN_WEEKS, check=False)
        res["decision_eval_crosscheck"] = res2["decision_eval_crosscheck"]
        self.assertEqual(json.dumps(res, sort_keys=True), json.dumps(res2, sort_keys=True))

    def test_synthetic_results_refused_under_data(self):
        with contextlib.redirect_stderr(io.StringIO()):
            code, _ = run_cli(E.main, ["--synthetic", "--synthetic-weeks", "3",
                                       "--out", str(P.DATA / "synthetic_results.json")])
        self.assertEqual(code, 2)
        self.assertFalse((P.DATA / "synthetic_results.json").exists())


if __name__ == "__main__":
    unittest.main()
