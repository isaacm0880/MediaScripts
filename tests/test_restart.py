"""Exercise the real HTTP server, process lifetime and persistent queue."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from urllib.request import Request, urlopen

SERVER = Path(__file__).resolve().parents[1] / "lib/dashboard/server.py"


class RestartTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root / "original.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=s=640x360:d=4",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                str(self.src),
            ],
            check=True,
        )
        self.options = dict(
            action="convert", path=str(self.src), profile="webm", track="all", quality="normal"
        )

    def start(self, **extra):
        env = dict(
            os.environ,
            HOME=str(self.root),
            XDG_STATE_HOME=str(self.root),
            XDG_CONFIG_HOME=str(self.root),
            BROWSER="true",
        )
        env.update(extra)
        proc = subprocess.Popen(
            [sys.executable, str(SERVER)],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=env,
            text=True,
        )
        self.addCleanup(proc.stdout.close)
        self.addCleanup(proc.wait, timeout=10)
        self.addCleanup(proc.terminate)
        self.url = proc.stdout.readline().split()[0]
        return proc

    def post(self, tool, **data):
        req = Request(
            self.url + "/" + tool + "/api",
            json.dumps(data).encode(),
            headers={"Origin": self.url, "Content-Type": "application/json"},
        )
        with urlopen(req, timeout=5) as response:
            result = json.load(response)
        self.assertNotIn("error", result)
        return result

    def wait(self, state):
        for _ in range(200):
            jobs = self.post("queue", action="list")["jobs"]
            if jobs and all(j["status"] == state for j in jobs):
                return jobs
            time.sleep(0.03)
        self.fail(jobs)

    def test_stop_with_backlog(self):
        original = self.src.read_bytes()
        proc = self.start()
        for _ in range(2):
            self.post("convert", **self.options)
        for _ in range(300):
            if list(self.root.glob(".media-tools-*/.frameconvert-*/result.webm")):
                break
            time.sleep(0.01)
        else:
            self.fail("The encoder did not start.")
        proc.terminate()
        proc.wait(timeout=10)
        self.start()
        self.assertEqual(len(self.wait("interrupted")), 2)
        self.assertFalse(list(self.root.glob(".media-tools-*")))
        self.assertFalse(list(self.root.glob("*.webm")))
        self.assertEqual(self.src.read_bytes(), original)

    def test_missing_dependency_then_retry(self):
        proc = self.start(PATH=str(self.root))
        key = self.post("convert", **dict(self.options, profile="mp4"))["job"]
        self.assertIn("ffprobe", self.wait("failed")[0]["error"])
        proc.terminate()
        proc.wait(timeout=10)
        self.start()
        retry = self.post("queue", action="retry", id=key)["job"]
        for _ in range(200):
            latest, old = self.post("queue", action="list")["jobs"]
            if latest["status"] == "completed":
                break
            time.sleep(0.03)
        self.assertEqual(old["status"], "failed")
        self.assertEqual(latest["id"], retry)
        self.assertTrue(Path(latest["result"]["output"]).is_file())
