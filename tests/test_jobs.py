import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'lib/dashboard'))
from jobs import Jobs, publish


class QueueTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.jobs = Jobs(self.root)
        self.addCleanup(lambda: self.jobs.close())

    def wait(self, key, state):
        for _ in range(200):
            job = self.jobs.get(key)
            if job['status'] == state:
                return job
            time.sleep(.02)
        self.fail(job)

    def test_cancel_retry_restart(self):
        bad = self.root/'broken.mp4'
        bad.write_bytes(b'bad')
        def submit():
            return self.jobs.submit('convert', dict(action='convert', path=str(bad)), self.root)['job']
        with self.jobs.lock:
            first, second = submit(), submit()
            self.jobs.action(dict(action='cancel', id=second))
        self.wait(first, 'running')
        self.jobs.action(dict(action='cancel', id=first))
        self.wait(second, 'cancelled')
        retry = self.jobs.action(dict(action='retry', id=first))['job']
        self.assertTrue(self.wait(retry, 'failed')['error'])
        with self.jobs.lock:
            self.jobs.save(self.jobs.get(first), status='running')
        self.jobs.close()
        self.jobs = Jobs(self.root)
        self.wait(first, 'interrupted')
        self.jobs.action(dict(action='clear'))
        self.assertFalse(self.jobs.all())
        self.assertEqual(bad.read_bytes(), b'bad')
        self.assertFalse(list(self.root.glob('.media-tools-*')))

    def test_collision(self):
        source = self.root/'song'
        source.write_bytes(b'original')
        self.assertEqual(publish(source, self.root), str(self.root/'song (1)'))
        self.assertEqual(source.read_bytes(), b'original')

    def test_preset_survives_clear(self):
        key = self.jobs.submit('trim', dict(action='enqueue', tolerance=5,
                               path=str(self.root/'missing'), choose=True), self.root)['job']
        self.wait(key, 'failed')
        self.jobs.action(dict(action='preset', id=key, name='Trim'))
        self.jobs.action(dict(action='clear'))
        preset = self.jobs.action(dict(action='list'))['presets']['Trim']
        self.assertEqual(preset['data'], dict(action='enqueue', tolerance=5))
