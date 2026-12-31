import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
import devbox_gc as gc


class Planner(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.job = self.root / 'job'
        self.job.mkdir()
        self.data = self.job / 'blob'
        self.data.write_bytes(b'x' * 65536)
        self.rule = dict(task='build', state='completed', exclusive=True, kind='scratch')

    def item(self, **changes):
        manifest = {'job': self.rule | changes}
        return gc.plan(self.root, manifest)['items'][0]

    def test_review_only(self):
        self.assertEqual(self.item()['action'], 'review')
        self.assertTrue(self.data.exists())

    def test_keep(self):
        for override in [dict(state='active'), dict(kind='cache'), dict(task=' '),
                         dict(exclusive='true'), dict(kind='unknown')]:
            self.assertEqual(self.item(**override)['action'], 'keep')
        self.assertEqual(gc.plan(self.root, {})['items'][0]['action'], 'keep')

    def test_git(self):
        (self.job / '.git').touch()
        self.assertEqual(self.item()['action'], 'keep')

    def test_link(self):
        (self.job / 'loop').symlink_to(self.root)
        self.assertEqual(self.item()['action'], 'keep')

    def test_hardlink(self):
        (self.job / 'copy').hardlink_to(self.data)
        self.assertEqual(self.item()['action'], 'keep')

    def test_rank(self):
        (self.root / 'small').touch()
        self.assertEqual(self.item()['name'], 'job')
        self.assertGreaterEqual(self.item()['bytes'], self.data.stat().st_blocks * 512)
