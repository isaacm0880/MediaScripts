"""Real new-tool cancellation/retry/restart preserve source and project state."""

import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib/dashboard"))
import scenepack as scene
import video_common as media
from jobs import Jobs


class VideoQueue(unittest.TestCase):
    def test_scene_cancel_retry_restart_and_safe_presets(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(os.environ, XDG_STATE_HOME=tmp, XDG_CONFIG_HOME=tmp),
        ):
            root = Path(tmp)
            source = root / "camera.mkv"
            media.run(
                media.ffmpeg(
                    [
                        "-f",
                        "lavfi",
                        "-i",
                        "testsrc2=s=320x180:r=24:d=8",
                        "-c:v",
                        "libx264",
                        "-preset",
                        "ultrafast",
                        source,
                    ]
                )
            )
            original = media.digest(source)
            doc = scene.create(source)
            jobs = Jobs(root / "queue")
            try:

                def wait(key, status):
                    for _ in range(1000):
                        row = jobs.get(key)
                        if row["status"] == status:
                            return row
                        if row["status"] == "failed":
                            self.fail(row)
                        time.sleep(0.01)
                    self.fail(row)

                def begun(key):
                    for _ in range(1000):
                        if (
                            scene.home() / (".media-tools-" + key) / "frames.sqlite"
                        ).exists():
                            return
                        if jobs.get(key)["status"] in ("failed", "completed"):
                            self.fail(jobs.get(key))
                        time.sleep(0.002)
                    self.fail("No preparation stage created")

                key = jobs.submit(
                    "scenepack", dict(action="prepare", id=doc["id"]), scene.home()
                )["job"]
                begun(key)
                jobs.action(dict(action="cancel", id=key))
                wait(key, "cancelled")
                retry = jobs.action(dict(action="retry", id=key))["job"]
                wait(retry, "completed")
                current = scene.load(doc["id"])
                scene.edit(
                    dict(
                        id=doc["id"],
                        revision=current["revision"],
                        operation="cut",
                        frame=5,
                    )
                )
                interrupted = jobs.submit(
                    "scenepack", dict(action="prepare", id=doc["id"]), scene.home()
                )["job"]
                begun(interrupted)
                jobs.close()
                jobs = Jobs(root / "queue")
                self.assertEqual(jobs.get(interrupted)["status"], "interrupted")
                self.assertEqual(scene.load(doc["id"])["state"]["cuts"][0]["frame"], 5)
                retry = jobs.action(dict(action="retry", id=interrupted))["job"]
                wait(retry, "completed")
                self.assertFalse(list(scene.home().glob(".media-tools-*")))
                self.assertEqual(media.digest(source), original)
                # Reusable options retain no source-plan/project/reference path pointers.
                with jobs.lock:
                    row = jobs.get(retry)
                    row["tool"] = "video"
                    row["data"] = dict(
                        action="export",
                        id="private-plan",
                        path="/private/input",
                        operation="lut",
                        confirm=True,
                        options=dict(
                            extra="/private/lut", paths="/private/other", time=1
                        ),
                    )
                    jobs.save(row)
                jobs.action(dict(action="preset", id=retry, name="Safe options"))
                preset = jobs.action(dict(action="list"))["presets"]["Safe options"][
                    "data"
                ]
                self.assertNotIn("/private", str(preset))
                self.assertNotIn("id", preset)
                self.assertEqual(preset["options"], dict(time=1))
            finally:
                jobs.close()
