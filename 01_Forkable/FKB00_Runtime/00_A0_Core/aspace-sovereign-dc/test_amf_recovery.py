import json
import unittest
from unittest.mock import patch
import amf_recovery as a


class RecoveryTests(unittest.TestCase):
    def test_dependency_chain(self):
        self.assertEqual(a.action(False, False, False, False, 0, 0), 'wait')
        self.assertEqual(a.action(True, False, False, False, 0, 0), 'start')
        self.assertEqual(a.action(True, True, True, False, 200, 6), 'online')
        self.assertEqual(a.action(False, True, False, False, 200, 6), 'wait')

    def test_port_collision_never_spawns_or_stops(self):
        for present in (True, False):
            self.assertEqual(a.action(True, present, False, True, 200, 8), 'conflict')

    def test_persistent_unhealthy_only(self):
        self.assertEqual(a.action(True, True, False, False, 120, 1), 'probing')
        self.assertEqual(a.action(True, True, False, False, 10, 8), 'probing')
        self.assertEqual(a.action(True, True, False, False, 120, 6), 'recycle')

    def test_collisions_isolate_only_managed_upstream(self):
        self.assertEqual(a.unsafe_upstream(set()), set())
        self.assertEqual(a.unsafe_upstream({'tools'}), {'relay', 'tunnel'})
        self.assertEqual(a.unsafe_upstream({'relay'}), {'tunnel'})
        self.assertEqual(a.unsafe_upstream({'tunnel'}), set())
        self.assertTrue(a.port_conflict([], [(a.LOCAL, 900)]))
        self.assertFalse(a.port_conflict([], []))

    def test_worker_and_orphan_detection(self):
        m = dict(schema='aspace.dc.runtime.v1', state='ONLINE', supervisor_pid=7,
                 pids=dict(m0=20, process=21, session=22, worker=23, gateway=24),
                 ports=dict(filesystem=83, process=84, session=85, worker=86, gateway=87))
        ls = {83+i: [(a.LOCAL, 20+i)] for i in range(5)}
        with patch.object(a.Path, 'read_text', return_value=json.dumps(m)):
            self.assertEqual(a.core_status([], {83:ls[83]}), 'orphan')
            core = type('P', (), dict(pid=7))()
            self.assertEqual(a.core_status([core],ls), 'online')
            del ls[86]
            self.assertNotEqual(a.core_status([core],ls), 'online')

    def test_bounded_backoff_and_reset(self):
        s = a.Service()
        for i in range(10):
            s.failure(100)
            self.assertGreater(s.retry, 100)
            self.assertLessEqual(s.retry, 220)
        s.success(125)
        self.assertGreater(s.strikes, 0)
        s.success(200)
        self.assertEqual(s.strikes, 0)

    def test_http_status_alone_insufficient(self):
        with patch.object(a, 'request', return_value=(200, b'{"ok":false}')):
            self.assertFalse(a.probe('relay'))
            self.assertFalse(a.probe('tools'))
        good = dict(service='aspace-sovereign-dc-relay', ok=True, oauth_enabled=True)
        with patch.object(a, 'request', side_effect=[(200,json.dumps(good).encode()),(401,b'')]):
            self.assertTrue(a.probe('relay'))
        with patch.object(a, 'request', return_value=(200,json.dumps(good).encode())):
            self.assertFalse(a.probe('relay'))

    def test_tunnel_rechecked_after_first_success(self):
        with patch.object(a, 'request', side_effect=[(200,b'ok'), (503,b'')]):
            self.assertTrue(a.probe('tunnel'))
            self.assertFalse(a.probe('tunnel'))

    def test_snapshot_rejects_mismatched_identity(self):
        self.assertFalse(a.matches('relay', ['pythonw.exe', 'other.py']))
        self.assertFalse(a.matches('tunnel', ['tunnel-client.exe', 'run', '--config', 'other.yaml']))
        for key in a.COMMANDS:
            self.assertTrue(a.matches(key, a.COMMANDS[key]))
