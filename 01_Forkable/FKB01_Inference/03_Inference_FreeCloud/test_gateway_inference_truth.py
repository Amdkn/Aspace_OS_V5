"""Local contract tests for honest gateway outcomes; no upstream network."""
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
    def request(self, upstream):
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
                        client.request("POST", "/v1/chat/completions", json.dumps(
                            {"messages": [{"role": "user", "content": "synthetic"}]}))
                        response = client.getresponse()
                        result = response.status, json.load(response)
                    finally:
                        client.close()
                finally:
                    server.shutdown()
                    thread.join()
        self.assertEqual(source.call_count, 1)
        return *result, ledger.record_outcome.call_args.args[1]

    def test_outage_invalid_and_legacy_fail_closed(self):
        legacy = completion("queued")
        legacy["aspace_routing"] = {"provider": "a0_egm_autonomous_fallback"}
        for v in (TimeoutError(), {}, [], legacy, completion(" "), {"error": "upstream unavailable"}):
            with self.subTest(value=v):
                status, body, upstream_ok = self.request(v)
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
        status, body, upstream_ok = self.request(completion("fixture completion"))
        self.assertEqual(status, 200)
        self.assertEqual(body["choices"], completion("fixture completion")["choices"])
        self.assertEqual(body["aspace_routing"]["mode"], "EGM_LIVE")
        self.assertTrue(upstream_ok)

    def test_structured_tool_call_is_a_completion_without_executing_it(self):
        sample = completion(None)
        sample["choices"][0]["message"]["tool_calls"] = [{"id": "fixture", "type": "function"}]
        status, body, upstream_ok = self.request(sample)
        self.assertEqual(status, 200)
        self.assertEqual(body["choices"], sample["choices"])
        self.assertTrue(upstream_ok)


if __name__ == "__main__":
    unittest.main()
