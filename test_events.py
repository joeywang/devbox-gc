import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class Lifecycle(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'jobs'
        self.root.mkdir()
        for name in ('job', 'cache', 'unknown'):
            (self.root / name).mkdir()
        self.events = self.root.parent / 'events.jsonl'
        self.start = dict(event='start', task='one', scratch=['job'], cache=['cache'])
        self.done = dict(event='complete', task='one')

    def cli(self, *rows, extra=()):
        self.events.write_text(''.join((r if isinstance(r, str) else json.dumps(r)) + '\n' for r in rows))
        return subprocess.run([sys.executable, str(Path(__file__).with_name('devbox_gc.py')),
                               str(self.root), '--events', str(self.events), *extra],
                              capture_output=True, text=True)

    def reviews(self, *rows):
        result = self.cli(*rows)
        self.assertEqual(result.returncode, 0, result.stderr)
        return {i['name'] for i in json.loads(result.stdout)['items'] if i['action'] == 'review'}

    def test_completion_only(self):
        marker = self.root / 'job' / 'marker'
        marker.write_text('unchanged')
        self.assertEqual(self.reviews(self.start), set())
        self.assertEqual(self.reviews(self.start, self.done), {'job'})
        self.assertEqual(marker.read_text(), 'unchanged')

    def test_shared_and_cache_override_completion(self):
        for key in ('scratch', 'cache'):
            other = {'event': 'start', 'task': 'two', key: ['job']}
            self.assertEqual(self.reviews(self.start, self.done, other), set())
            self.assertEqual(self.reviews(other, self.start, self.done, dict(self.done, task='two')), set())
        self.assertEqual(self.reviews(dict(self.start, cache=['job']), self.done), set())

    def test_reject_invalid_log_without_report(self):
        for rows in [(self.done,), (self.start, self.start), (self.start, self.done, self.done),
                     (dict(self.start, scratch=['../job']),), (dict(self.start, cache='cache'),),
                     (dict(self.start, task=' '),), (dict(self.start, event='unknown'),),
                     (self.start, self.done, '{'), (self.start, '{"event":"start","event":"complete","task":"one"}')]:
            with self.subTest(rows=rows):
                result = self.cli(*rows)
                self.assertEqual(result.returncode, 2)
                self.assertFalse(result.stdout)
        self.assertEqual(self.cli(self.start, extra=['--manifest', str(self.events)]).returncode, 2)
