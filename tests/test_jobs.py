import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib/dashboard"))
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
            if job["status"] == state:
                return job
            time.sleep(0.02)
        self.fail(job)

    def test_cancel_retry_restart(self):
        bad = self.root / "broken.mp4"
        bad.write_bytes(b"bad")

        def submit():
            return self.jobs.submit("convert", dict(action="convert", path=str(bad)), self.root)[
                "job"
            ]

        with self.jobs.lock:
            first, second = submit(), submit()
            self.jobs.action(dict(action="cancel", id=second))
        self.wait(first, "running")
        self.jobs.action(dict(action="cancel", id=first))
        self.wait(second, "cancelled")
        retry = self.jobs.action(dict(action="retry", id=first))["job"]
        self.assertTrue(self.wait(retry, "failed")["error"])
        with self.jobs.lock:
            self.jobs.save(self.jobs.get(first), status="running")
        self.jobs.close()
        self.jobs = Jobs(self.root)
        self.wait(first, "interrupted")
        self.jobs.action(dict(action="clear"))
        self.assertFalse(self.jobs.all())
        self.assertEqual(bad.read_bytes(), b"bad")
        self.assertFalse(list(self.root.glob(".media-tools-*")))

    def test_collision(self):
        source = self.root / "song"
        source.write_bytes(b"original")
        self.assertEqual(publish(source, self.root), str(self.root / "song (1)"))
        self.assertEqual(source.read_bytes(), b"original")

    def test_publish_without_hardlinks(self):
        import errno
        import subprocess
        from unittest.mock import patch

        source = self.root / "no-hardlinks.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                        "testsrc2=s=160x90:d=0.3", "-c:v", "libx264", str(source)], check=True)
        original = source.read_bytes()
        data = dict(action="convert", path=str(source), profile="mp4", quality="normal", track="all")
        with patch("jobs.os.link", side_effect=OSError(errno.EPERM, "Hard links unsupported")):
            job = self.wait(self.jobs.submit("convert", data, self.root)["job"], "completed")
        output = Path(job["result"]["output"])
        self.assertNotEqual(output, source)
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(output), "-f", "null", "-"], check=True)
        self.assertEqual(source.read_bytes(), original)
        for _ in range(100):
            if not list(self.root.glob(".media-tools-*")):
                break
            time.sleep(.01)
        self.assertFalse(list(self.root.glob(".media-tools-*")))

    def test_preset_survives_clear(self):
        key = self.jobs.submit(
            "trim",
            dict(action="enqueue", tolerance=5, path=str(self.root / "missing"), choose=True),
            self.root,
        )["job"]
        self.wait(key, "failed")
        self.jobs.action(dict(action="preset", id=key, name="Trim"))
        self.jobs.action(dict(action="clear"))
        preset = self.jobs.action(dict(action="list"))["presets"]["Trim"]
        self.assertEqual(preset["data"], dict(action="enqueue", tolerance=5))

    def test_cancel_active_process_then_clear(self):
        import subprocess

        src = self.root / "long.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=s=640x360:d=3",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                str(src),
            ],
            check=True,
        )
        data = dict(action="convert", path=str(src), profile="webm", quality="normal", track="all")
        key = self.jobs.submit("convert", data, self.root)["job"]
        for _ in range(300):
            if list(self.root.glob(".media-tools-*/.frameconvert-*/result.webm")):
                break
            time.sleep(0.01)
        else:
            self.fail(self.jobs.get(key))
        self.jobs.action(dict(action="cancel", id=key))
        self.jobs.action(dict(action="clear"))
        data["profile"] = "mp4"
        next_key = self.jobs.submit("convert", data, self.root)["job"]
        self.wait(next_key, "completed")
        self.assertFalse(list(self.root.glob("*.webm")))
        self.assertFalse(list(self.root.glob(".media-tools-*")))

    @unittest.skipUnless(os.getenv("MEDIA_TEST_VAAPI"), "Opt-in VA-API device test")
    def test_gpu(self):
        import subprocess

        src = self.root / "test.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=s=640x360:d=1",
                "-c:v",
                "libx264",
                str(src),
            ],
            check=True,
        )
        for profile, codec in [("gpu", "h264"), ("gpu265", "hevc")]:
            data = dict(
                action="convert", path=str(src), profile=profile, quality="normal", track="all"
            )
            job = self.wait(self.jobs.submit("convert", data, self.root)["job"], "completed")
            output = job["result"]["output"]
            self.assertEqual(
                subprocess.check_output(
                    [
                        "ffprobe",
                        "-v",
                        "error",
                        "-show_entries",
                        "stream=codec_name",
                        "-of",
                        "csv=p=0",
                        output,
                    ],
                    text=True,
                ).strip(),
                codec,
            )
