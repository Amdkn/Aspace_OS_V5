"""Local contract tests for honest gateway outcomes; no upstream network."""
from concurrent.futures import ThreadPoolExecutor
import http.client
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import MagicMock, Mock, patch

import aspace_freecloud_gateway as g


def completion(content):
    return {"object": "chat.completion", "choices": [
        {"message": {"role": "assistant", "content": content}}]}


class ScheduledSeed(unittest.TestCase):
    def test_seed_only_survives_a_fresh_process_without_inference(self):
        launcher = """
import runpy
import sys
from unittest.mock import patch
gateway = sys.argv[1]
sys.argv = [gateway, "--seed-only"]
with patch("urllib.request.urlopen", side_effect=AssertionError("upstream call")) as provider:
    with patch("http.server.ThreadingHTTPServer", side_effect=AssertionError("HTTP listener")) as listener:
        runpy.run_path(gateway, run_name="__main__")
        provider.assert_not_called()
        listener.assert_not_called()
"""
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            gateway = root / "fixture" / "inference" / "gateway" / Path(g.__file__).name
            gateway.parent.mkdir(parents=True)
            gateway.write_bytes(Path(g.__file__).read_bytes())
            (root / ".gitmodules").write_text(
                '[submodule "fixture"]\n  path = fixture/component\n',
                encoding="utf-8",
            )
            for expected in (1, 0):
                result = subprocess.run(
                    [sys.executable, "-I", "-c", launcher, str(gateway)],
                    check=True, capture_output=True, text=True, timeout=10,
                )
                self.assertEqual(json.loads(result.stdout), {
                    "seeded_missions": expected,
                    "total_missions_in_db": 1,
                    "scope": "queue-seed-only",
                    "inference_attempted": False,
                })


class InferenceTruth(unittest.TestCase):
    def request(self, upstream, payload=None, expect_calls=1, raw=None, headers=None):
        ledger = Mock()
        ledger.reserve_provider_attempt.side_effect = [
            {"provider_id": "fixture", "endpoint": "http://127.0.0.1:1/test"}, None]
        router = g.GoldfishInferenceRouter(ledger)
        source = MagicMock()
        if isinstance(upstream, Exception):
            source.side_effect = upstream
        else:
            source.return_value.__enter__.return_value.read.return_value = json.dumps(upstream, ensure_ascii=False).encode()
        with patch.object(g, "ROUTER", router), patch.object(g.urllib.request, "urlopen", source):
            with ThreadingHTTPServer(("127.0.0.1", 0), g.AspaceGatewayHandler) as server:
                thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .01}, daemon=True)
                thread.start()
                try:
                    client = http.client.HTTPConnection(*server.server_address, timeout=3)
                    try:
                        body = raw if raw is not None else json.dumps(
                            {"messages": [{"role": "user", "content": "synthetic"}]}
                            if payload is None else payload)
                        client.request("POST", "/v1/chat/completions", body, headers=headers or {})
                        response = client.getresponse()
                        result = response.status, json.load(response)
                    finally:
                        client.close()
                finally:
                    server.shutdown()
                    thread.join()
        self.assertEqual(source.call_count, expect_calls)
        return (*result, ledger.record_outcome.call_args.args[1]
                if ledger.record_outcome.called else None, source)

    def test_malformed_chat_json_is_rejected_before_routing(self):
        for raw in ("", "{", "null", "[]", '{"messages":[false]}', b'\xff'):
            with self.subTest(raw=raw):
                status, body, outcome, _ = self.request(None, raw=raw, expect_calls=0)
                self.assertEqual(status, 400)
                self.assertEqual(body["error"]["code"], "invalid_chat_request")
                self.assertIsNone(outcome)

    def test_rejects_oversize_before_reading_the_body(self):
        status, body, outcome, _ = self.request(
            None, raw="", headers={"Content-Length":"1048577"}, expect_calls=0)
        self.assertEqual(status, 413)
        self.assertEqual(body["error"]["code"], "chat_body_too_large")
        self.assertIsNone(outcome)

    def test_fiber_envelope_preserves_prompt_without_forwarding_lease(self):
        payload = {"model": "test-model", "messages": [{"role": "user", "content": "hello"}]}
        envelope = {"request_id": "local-1", "fiber_id": "fiber:a0:test",
                    "operation": "chat", "lease_token": "synthetic-lease", "payload": payload}
        status, _, _, source = self.request(completion("fixture"), envelope)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(source.call_args.args[0].data), payload)

    def test_non_chat_or_malformed_fiber_envelope_never_calls_provider(self):
        for operation, payload in (("dispatch", {"messages": []}), ("chat", {}),
                                   ("chat", {"messages": ["not a message"]})):
            with self.subTest(operation=operation, payload=payload):
                status, body, outcome, _ = self.request(
                    completion("fixture"), {"fiber_id": "test", "operation": operation,
                                             "lease_token": "fixture", "payload": payload},
                    expect_calls=0,
                )
                self.assertEqual(status, 400)
                self.assertEqual(body["error"]["code"], "invalid_chat_envelope")
                self.assertIsNone(outcome)

    def test_outage_invalid_and_legacy_fail_closed(self):
        legacy = completion("queued")
        legacy["aspace_routing"] = {"provider": "a0_egm_autonomous_fallback"}
        for v in (TimeoutError(), {}, [], legacy, completion(" "), {"error": "upstream unavailable"}):
            with self.subTest(value=v):
                status, body, upstream_ok, _ = self.request(v)
                self.assertEqual(status, 503)
                self.assertEqual(body["error"]["code"], "inference_unavailable")
                self.assertNotIn("choices", body)
                self.assertFalse(upstream_ok)

    def test_empty_provider_pool_reports_unavailable(self):
        with TemporaryDirectory() as directory:
            ledger = g.ElephantStateLedger(Path(directory) / "quota.db")
            with ledger._connect() as db:
                db.execute("update provider_health set used_today = daily_limit")
            with patch.object(g.urllib.request, "urlopen") as upstream:
                body = g.GoldfishInferenceRouter(ledger).dispatch_chat_completion(
                    {"messages": [{"role": "user", "content": "synthetic"}]})
            upstream.assert_not_called()
            with ledger._connect() as db:
                self.assertEqual(db.execute(
                    "select count(*) from provider_health where used_today > daily_limit"
                ).fetchone()[0], 0)
        self.assertEqual(body["error"]["code"], "inference_unavailable")
        self.assertNotIn("choices", body)

    def test_provider_response_preserved(self):
        status, body, upstream_ok, _ = self.request(completion("fixture completion"))
        self.assertEqual(status, 200)
        self.assertEqual(body["choices"], completion("fixture completion")["choices"])
        self.assertEqual(body["aspace_routing"]["mode"], "EGM_LIVE")
        self.assertTrue(upstream_ok)

    def test_upstream_completion_byte_limit(self):
        limit = 256
        for extra, expected in ((0, 200), (1, 503)):
            with self.subTest(extra=extra):
                # Non-ASCII content exercises byte length rather than character count.
                text = "café"
                remaining = limit + extra - len(json.dumps(completion(text), ensure_ascii=False).encode())
                sample = completion(text + " " * remaining)
                with patch.object(g, "MAX_UPSTREAM_COMPLETION_BYTES", limit):
                    status, body, upstream_ok, source = self.request(sample)
                source.return_value.__enter__.return_value.read.assert_called_once_with(limit + 1)
                self.assertEqual(status, expected)
                self.assertEqual(upstream_ok, extra == 0)
                if extra:
                    self.assertNotIn("choices", body)
                    self.assertEqual(body["error"]["code"], "inference_unavailable")
                else:
                    self.assertEqual(body["choices"], sample["choices"])

    def test_structured_tool_call_is_a_completion_without_executing_it(self):
        sample = completion(None)
        sample["choices"][0]["message"]["tool_calls"] = [
            {"id": "fixture", "type": "function", "function": {"name": "lookup", "arguments": "{}"}}
        ]
        status, body, upstream_ok, _ = self.request(sample)
        self.assertEqual(status, 200)
        self.assertEqual(body["choices"], sample["choices"])
        self.assertTrue(upstream_ok)

    def test_invalid_tool_call_envelope_is_not_an_upstream_success(self):
        malformed = [
            [None],
            [{"id": "fixture", "type": "function"}],
            [{"id": " ", "type": "function", "function": {"name": "lookup", "arguments": "{}"}}],
            [{"id": "fixture", "type": "function", "function": {"name": " ", "arguments": "{}"}}],
            [{"id": "fixture", "type": "function", "function": {"name": "lookup", "arguments": {}}}],
        ]
        for calls in malformed:
            with self.subTest(calls=calls):
                sample = completion(None)
                sample["choices"][0]["message"]["tool_calls"] = calls
                status, body, upstream_ok, _ = self.request(sample)
                self.assertEqual(status, 503)
                self.assertEqual(body["error"]["code"], "inference_unavailable")
                self.assertFalse(upstream_ok)

    def test_provider_budget_is_reserved_before_each_concurrent_attempt(self):
        with TemporaryDirectory() as directory:
            ledger = g.ElephantStateLedger(Path(directory) / "concurrent-budget.db")
            with ledger._connect() as db:
                db.execute("delete from provider_health")
                db.execute("insert into provider_health(provider_id,tier,endpoint,daily_limit) values (?,?,?,?)",
                           ("fixture", 1, "http://127.0.0.1:1/test", 3))
            router = g.GoldfishInferenceRouter(ledger)
            requests = threading.Barrier(12)
            def source(*args, **kwargs):
                time.sleep(.12)
                response = MagicMock()
                response.__enter__.return_value.read.return_value = json.dumps(completion("fixture")).encode()
                return response
            def submit(_):
                requests.wait(timeout=10)
                return router.dispatch_chat_completion({"messages":[{"role":"user","content":"fixture"}]})
            with patch.object(g.urllib.request, "urlopen", side_effect=source) as upstream:
                with ThreadPoolExecutor(max_workers=12) as pool:
                    results = list(pool.map(submit, range(12)))
            self.assertEqual(upstream.call_count, 3)
            self.assertEqual(sum("choices" in response for response in results), 3)
            with ledger._connect() as db:
                self.assertEqual(db.execute("select used_today from provider_health").fetchone()[0], 3)

    def test_uncertain_failed_attempt_is_charged_and_fallback_is_also_charged(self):
        with TemporaryDirectory() as directory:
            ledger = g.ElephantStateLedger(Path(directory) / "fallback-budget.db")
            with ledger._connect() as db:
                db.execute("delete from provider_health")
                db.executemany(
                    "insert into provider_health(provider_id,tier,endpoint,daily_limit) values (?,?,?,?)",
                    [(k, 1, "http://127.0.0.1:1/" + k, 1) for k in ("a", "b")])
            router = g.GoldfishInferenceRouter(ledger)
            body = {"messages": [{"role": "user", "content": "fixture"}]}
            response = MagicMock()
            response.__enter__.return_value.read.return_value = json.dumps(completion("fixture")).encode()
            with patch.object(g.urllib.request, "urlopen", side_effect=[TimeoutError(), response]) as upstream:
                self.assertEqual(router.dispatch_chat_completion(body)["aspace_routing"]["provider"], "b")
                self.assertEqual(router.dispatch_chat_completion(body)["error"]["code"], "inference_unavailable")
                self.assertEqual(upstream.call_count, 2)
            with ledger._connect() as db:
                self.assertEqual([tuple(r) for r in db.execute(
                    "select provider_id,used_today,consecutive_failures from provider_health order by provider_id")],
                    [("a", 1, 1), ("b", 1, 0)])

    def test_queue_claims_are_unique_and_committed_before_http_response(self):
        class TestServer(ThreadingHTTPServer):
            request_queue_size = 40
        with TemporaryDirectory() as directory:
            ledger = g.ElephantStateLedger(Path(directory) / "claim.db")
            now = 100
            with ledger._connect() as db:
                db.executemany("""INSERT INTO goldfish_missions (
                    mission_id,target_submodule,holon_owner,area_code,runner_target,
                    goldfish_prompt,validation_cmd,created_at) VALUES (?,?,?,?,?,?,?,?)""",
                    [(f"fixture-{i}","local","test","test","local","not executed","unused",now)
                     for i in range(3)])
            with patch.object(g,"LEDGER",ledger), patch.object(g.urllib.request,"urlopen") as upstream:
                with TestServer(("127.0.0.1",0),g.AspaceGatewayHandler) as server:
                    thread=threading.Thread(target=server.serve_forever,
                        kwargs={"poll_interval":.01},daemon=True)
                    thread.start()
                    try:
                        def consume(_):
                            client=http.client.HTTPConnection(*server.server_address,timeout=10)
                            try:
                                client.request("GET","/v1/egm/next-mission")
                                response=client.getresponse()
                                self.assertEqual(response.status,200)
                                row=json.load(response)["mission"]
                                if row is not None:
                                    with ledger._connect() as other:
                                        persisted=other.execute("select status from goldfish_missions where mission_id=?",
                                            (row["mission_id"],)).fetchone()[0]
                                    return row["mission_id"], row["status"], persisted
                                return None
                            finally:
                                client.close()
                        with ThreadPoolExecutor(max_workers=12) as pool:
                            results=list(pool.map(consume,range(24)))
                    finally:
                        server.shutdown()
                        thread.join()
                upstream.assert_not_called()
            claimed=[x for x in results if x]
            self.assertEqual([x[0] for x in sorted(claimed)],[f"fixture-{i}" for i in range(3)])
            self.assertEqual({x[1:] for x in claimed},{("DISPATCHED","DISPATCHED")})
            self.assertEqual(results.count(None),21)


if __name__ == "__main__":
    unittest.main()
