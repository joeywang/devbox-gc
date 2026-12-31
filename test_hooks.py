import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class HookTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / 'root'
        self.root.mkdir()
        for name in ('job', 'cache'):
            (self.root / name).mkdir()
        self.log = self.root.parent / 'events'
        self.command = [sys.executable, 'devbox_hook.py', self.root, '--events', self.log]
        self.start = ['start', 't1', '--scratch', 'job', '--cache', 'cache']

    def hook(self, *args):
        return subprocess.run(self.command + list(args), capture_output=True).returncode

    def report(self):
        data = subprocess.check_output([sys.executable, 'devbox_gc.py', self.root, '--events', self.log])
        return {i['name']: i['action'] for i in json.loads(data)['items']}

    def test_lifecycle(self):
        self.assertEqual(self.hook(*self.start), 0)
        self.assertEqual(self.report(), {'job': 'keep', 'cache': 'keep'})
        self.assertEqual(self.hook('complete', 't1'), 0)
        self.assertEqual(self.report(), {'job': 'review', 'cache': 'keep'})
        self.assertTrue((self.root / 'job').exists())

    def test_lease_expiry_is_advisory(self):
        import json
        import devbox_gc
        self.assertEqual(self.hook(*self.start, '--lease-seconds', '60'), 0)
        self.assertEqual(self.hook('heartbeat', 't1'), 0)
        last = json.loads(self.log.read_text().splitlines()[-1])
        with self.log.open() as stream:
            rules = devbox_gc.parse_events(stream, now=last['at'] + 60)
        self.assertEqual(rules['job']['state'], 'expired')
        items = devbox_gc.plan(self.root, rules)['items']
        self.assertTrue(all(item['action'] == 'keep' for item in items))
        self.assertTrue(any('lease-expired' in item['reasons'] for item in items))
        self.assertEqual(self.hook('complete', 't1'), 0)
        self.assertNotEqual(self.hook('heartbeat', 't1'), 0)

    def test_legacy_and_invalid_leases(self):
        self.assertNotEqual(self.hook(*self.start, '--lease-seconds', '0'), 0)
        self.assertEqual(self.hook(*self.start), 0)
        self.assertNotEqual(self.hook('heartbeat', 't1'), 0)

    def test_duplicate_writers(self):
        procs = [subprocess.Popen(self.command + self.start, stderr=subprocess.DEVNULL) for _ in range(4)]
        self.assertEqual(sum(p.wait() == 0 for p in procs), 1)
        self.assertEqual(len(self.log.read_bytes().splitlines()), 1)

    def test_partial_log(self):
        self.log.write_bytes(b'{"event":')
        self.assertNotEqual(self.hook(*self.start), 0)
        self.assertEqual(self.log.read_bytes(), b'{"event":')

    def test_inside_root(self):
        self.command[-1] = self.root / 'events'
        self.assertNotEqual(self.hook(*self.start), 0)
        self.assertFalse(self.command[-1].exists())
