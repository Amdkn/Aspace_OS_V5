import json
from pathlib import PurePosixPath as Path
import unittest
from install_wsl_rig_service import render_unit, systemd_quote

class ServiceContractTests(unittest.TestCase):
    def test_loopback_service_and_argv(self):
        text = render_unit(Path("/opt/aspace/rig"), Path("/root/.infinity"),
                           "/mnt/c/Python314/python.exe", "C:/Example Path/bridge.py")
        self.assertIn('Environment="INFINITY_WS_BIND=127.0.0.1"', text)
        self.assertIn('Restart=on-failure', text)
        self.assertIn('StartLimitBurst=3', text)
        self.assertIn('UMask=0077', text)
        self.assertIn('ExecStart="/opt/aspace/rig"', text)
        self.assertIn("Example Path", text)
    def test_newlines_refused(self):
        with self.assertRaises(ValueError):
            systemd_quote("test\nExecStart=other")
    def test_systemd_expansion_escaped(self):
        self.assertEqual(systemd_quote("a%b"), '"a%%b"')

if __name__ == "__main__":
    unittest.main()
