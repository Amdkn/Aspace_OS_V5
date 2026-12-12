"""Local contract tests for honest gateway outcomes; no upstream network."""
from concurrent.futures import ThreadPoolExecutor
import http.client
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import MagicMock, Mock, patch

import aspace_freecloud_gateway as g


def completion(content):
    return {"object": "chat.completion", "choices": [
        {"message": {"role": "assistant", "content": content}}]}


class InferenceTruth(unittest.TestCase):
    def request(self, upstream, payload=None, expect_calls=1, raw=None, headers=None):
        ledger = Mock()
        ledger.select_healthy_provider.return_value = {
            "provider_id": "fixture", "endpoint": "http://127.0.0.1:1/test"}
        router = g.GoldfishInferenceRouter(ledger)
        source = MagicMock()
        if isinstance(upstream, Exception):
            source.side_effect = upstream
        else:
            source.return_value.__enter__.return_value.read.return_value = json.dumps(upstream).encode()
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

    def test_structured_tool_call_is_a_completion_without_executing_it(self):
        sample = completion(None)
        sample["choices"][0]["message"]["tool_calls"] = [{"id": "fixture", "type": "function"}]
        status, body, upstream_ok, _ = self.request(sample)
        self.assertEqual(status, 200)
        self.assertEqual(body["choices"], sample["choices"])
        self.assertTrue(upstream_ok)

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
