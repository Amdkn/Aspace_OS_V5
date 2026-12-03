import json
import tempfile
import unittest
from pathlib import Path
from sovereign_dc_bridge import gateway_url


class EndpointTests(unittest.TestCase):
    def test_manifest(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "runtime.json"
            data = {"schema": "aspace.dc.runtime.v1", "state": "ONLINE",
                    "gateway_url": "http://127.0.0.1:54321/mcp",
                    "ports": {"gateway": 54321}}
            path.write_text(json.dumps(data))
            self.assertEqual(gateway_url(path), data["gateway_url"])
            for bad in ("http://example.com:54321/mcp",
                        "http://127.0.0.1:54322/mcp",
                        "http://127.0.0.1:54321/other",
                        "http://127.0.0.1:54321/mcp?x=1",
                        "http://name@127.0.0.1:54321/mcp",
                        "https://127.0.0.1:54321/mcp"):
                path.write_text(json.dumps(dict(data, gateway_url=bad)))
                with self.assertRaises(RuntimeError):
                    gateway_url(path)
            path.write_text(json.dumps(dict(data, state="DEGRADED")))
            with self.assertRaises(RuntimeError):
                gateway_url(path)


if __name__ == "__main__":
    unittest.main()
