"""Offline regression for the Edge target selector. Run with Python on Bash hosts."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github/workflows/aspace-v5-deploy-edge.yml"

def step(source, prefix):
    return next(block for block in source.split("\n      - name: ") if block.startswith(prefix))

def shell(block):
    return "\n".join(line[10:] for line in block.split("        run: |\n", 1)[1].rstrip().splitlines())

def run(script, **env):
    # No inherited tokens, executable search path, or real endpoint calls.
    return subprocess.run(["/bin/bash", "-eu", "-c", script], env={"PATH": "/nonexistent", **env},
                          capture_output=True, text=True, timeout=5)

class EdgeTargetRouting(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not Path("/bin/bash").is_file():
            raise unittest.SkipTest("/bin/bash is required for the workflow shell replay")
        src = WORKFLOW.read_text(encoding="utf-8")
        cls.selector = shell(step(src, "Resolve Edge deployment target"))
        cls.ssh = step(src, "Sync to VPS / CoolEmbrl Edge via SSH")
        cls.web = step(src, "Trigger CoolEmbrl / Coolify Edge Webhooks")

    def select(self, event, target):
        with TemporaryDirectory() as scratch:
            output = Path(scratch) / "outputs"
            result = run(self.selector, EVENT_NAME=event, TARGET_INPUT=target, GITHUB_OUTPUT=str(output))
            payload = output.read_text() if output.exists() else ""
        return result.returncode, dict(x.split("=", 1) for x in payload.splitlines())

    def test_explicit_routes_and_push_default(self):
        for event, target, expected in [
            ("push", "", ("true", "true", "true")),
            ("push", "vps_ssh", ("true", "true", "true")),
            ("workflow_dispatch", "all", ("true", "true", "true")),
            ("workflow_dispatch", "vps_ssh", ("true", "false", "false")),
            ("workflow_dispatch", "coolembrl_webhook", ("false", "false", "true")),
        ]:
            with self.subTest(event=event, target=target):
                self.assertEqual(self.select(event, target), (0, dict(zip(("ssh", "coolify", "coolembrl"), expected))))

    def test_invalid_target_has_no_positive_outputs(self):
        for event, target in [("workflow_dispatch", ""), ("workflow_dispatch", "unknown"),
                              ("workflow_dispatch", "all; echo bad"), ("pull_request", "all")]:
            with self.subTest(event=event, target=target):
                self.assertEqual(self.select(event, target), (1, {}))

    def test_ssh_requires_selection_and_credentials(self):
        self.assertIn("if: steps.edge-target.outputs.ssh == 'true' && env.VPS_HOST != '' && env.SSH_PRIVATE_KEY != ''", self.ssh)

    def test_webhook_selection_is_passed_to_the_shell(self):
        self.assertIn("if: steps.edge-target.outputs.coolify == 'true' || steps.edge-target.outputs.coolembrl == 'true'", self.web)
        for var, output in [("ENABLE_COOLIFY", "coolify"), ("ENABLE_COOLEMBRL", "coolembrl")]:
            self.assertRegex(self.web, rf"{var}: .*steps\.edge-target\.outputs\.{output}\b")

    def test_only_selected_configured_webhooks_are_called(self):
        # Deliberately run the exact shell with curl shadowed by a function.
        body = 'curl() { printf "%s\n" "$4"; }\n' + shell(self.web)
        for target in ("all", "vps_ssh", "coolembrl_webhook"):
            ret, flags = self.select("workflow_dispatch", target)
            self.assertEqual(ret, 0)
            for coolify in ("", "COOLIFY_STUB"):
                for coolembrl in ("", "COOLEMBRL_STUB"):
                    with self.subTest(target=target, coolify=coolify, coolembrl=coolembrl):
                        result = run(body, ENABLE_COOLIFY=flags["coolify"], ENABLE_COOLEMBRL=flags["coolembrl"],
                                     COOLIFY_WEBHOOK_URL=coolify, COOLEMBRL_WEBHOOK_URL=coolembrl)
                        expected = [value for value, key in [(coolify, "coolify"), (coolembrl, "coolembrl")]
                                    if value and flags[key] == "true"]
                        self.assertEqual((result.returncode, result.stdout.splitlines()), (0, expected))

if __name__ == "__main__":
    unittest.main()
