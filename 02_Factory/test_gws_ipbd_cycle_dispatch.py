"""Exercise the advertised dispatcher entry points with no credentials."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from test_ipbd_12wy_cycle import cycle_fixture


class DispatcherPreviewTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        here = Path(__file__).resolve().parent
        self.core = Path("02_Factory/gws_lifeos_n8n_dispatcher.py")
        self.edge = Path("02_Factory/07_Edge_CoolEmbrl_VPS/gws_lifeos_n8n_dispatcher.py")
        self.cascade = Path("02_Factory/ipbd_4d_chronos_cascade.py")
        for rel in (self.core, self.edge, self.cascade):
            dest = self.root / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(here.parent / rel, dest)
        (self.root / ".gitmodules").touch()
        self.memo = self.root / "00_Memoire"
        self.memo.mkdir()
        self.report = self.memo / "gws_n8n_last_dispatch.json"
        self.state = self.memo / "bundle/areas_os/J1_Jerry_Macro_CrossOS/IPBD_4D_CHRONOS_STATE.json"
        self.state.parent.mkdir(parents=True)
        for f in (self.report, self.state):
            f.write_bytes(b"unchanged fixture\n")
        self.trap = self.root / "gws-called"
        fakebin = self.root / "fakebin"
        fakebin.mkdir()
        gws = fakebin / "gws"
        gws.write_text("#!/bin/sh\nprintf 'was called' > \"$GWS_TRAP\"\nexit 99\n")
        gws.chmod(0o700)
        self.env = {**os.environ, "PATH": str(fakebin) + os.pathsep + os.environ.get("PATH", ""),
                    "GWS_TRAP": str(self.trap), "PYTHONDONTWRITEBYTECODE": "1"}
        for name in ("GWS_CREDENTIALS_JSON", "ANTHROPIC_API_KEY",
                     "GOOGLE_APPLICATION_CREDENTIALS", "SUPABASE_SERVICE_ROLE_KEY"):
            self.env.pop(name, None)

    def invoke(self, script, payload, *args):
        return subprocess.run(
            [sys.executable, str(self.root / script), "--action", "ipbd-cycle-preview", *args],
            cwd=self.root, env=self.env, input=payload, capture_output=True, text=True, encoding="utf-8",
        )

    def assert_preserved(self):
        self.assertEqual(self.report.read_bytes(), b"unchanged fixture\n")
        self.assertEqual(self.state.read_bytes(), b"unchanged fixture\n")
        self.assertFalse(self.trap.exists())

    @unittest.skipUnless(os.name == "posix", "POSIX fake CLI fixture")
    def test_edge_and_core_render_same_cycle_without_effects(self):
        payload = json.dumps(cycle_fixture())
        core = self.invoke(self.core, payload)
        edge = self.invoke(self.edge, payload)
        self.assertEqual((core.returncode, edge.returncode), (0, 0), (core.stderr, edge.stderr))
        self.assertEqual(core.stdout, edge.stdout)
        standalone = subprocess.run([sys.executable, str(self.root / self.cascade), "--cycle-stdin"],
                                    cwd=self.root, env=self.env, input=payload,
                                    capture_output=True, text=True, encoding="utf-8", check=True)
        self.assertEqual(core.stdout, standalone.stdout)
        proof = json.loads(edge.stdout)
        self.assertEqual(sum(len(w["domains"]) for w in proof["weeks"]), 96)
        self.assertEqual(proof["delegations_dispatched"], 0)
        self.assertFalse(proof["workspace_synced"])
        self.assert_preserved()

    @unittest.skipUnless(os.name == "posix", "POSIX fake CLI fixture")
    def test_invalid_partial_input_and_scope_leave_no_effects(self):
        payload = cycle_fixture()
        payload["calendar"].pop()
        bad = self.invoke(self.edge, json.dumps(payload))
        self.assertEqual(bad.returncode, 2)
        self.assertEqual(bad.stdout, "")
        self.assertIn("calendar missing 1 cell(s): S12: LD08", bad.stderr)
        single = self.invoke(self.core, json.dumps(cycle_fixture()), "--vessel", "23_12WY_SNW")
        self.assertEqual(single.returncode, 2)
        self.assertEqual(single.stdout, "")
        self.assert_preserved()

    @unittest.skipUnless(os.name == "posix", "POSIX fake CLI fixture")
    def test_routine_dispatch_does_not_start_ipbd(self):
        # An old implicit child call would terminate or write the trap.
        trap_path = self.root / "implicit-cascade-called"
        (self.root / self.cascade).write_text(
            "from pathlib import Path\nPath(" + repr(str(trap_path)) + ").touch()\n"
        )
        result = subprocess.run([sys.executable, str(self.root / self.core)],
                                cwd=self.root, env=self.env, capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(result.stdout)["pipeline"]["4_ai_cluster"]["ipbd_4d_cascade"],
                         "NOT_REQUESTED")
        self.assertFalse(trap_path.exists())
        self.assertFalse(self.trap.exists())
        self.assertEqual(self.state.read_bytes(), b"unchanged fixture\n")
