"""Disposable source footage only: frame coordinates, cuts, proposals and exports."""

import json
import os
from pathlib import Path
import sqlite3
import subprocess as sp
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib/dashboard"))
import scenepack as scene
import scene_export
import video_common as media
from jobs import publish


class Scenes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        env = patch.dict(
            os.environ,
            XDG_STATE_HOME=str(self.root / "state"),
            XDG_CONFIG_HOME=str(self.root / "config"),
        )
        env.start()
        self.addCleanup(env.stop)
        self.path = self.root / "test.mkv"
        media.run(
            media.ffmpeg(
                [
                    "-f",
                    "lavfi",
                    "-i",
                    "color=red:s=160x90:r=12:d=1",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=blue:s=160x90:r=12:d=1",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=green:s=160x90:r=12:d=1",
                    "-f",
                    "lavfi",
                    "-i",
                    "sine=frequency=440:duration=3",
                    "-f",
                    "lavfi",
                    "-i",
                    "sine=frequency=880:duration=3",
                    "-filter_complex",
                    "[0:v][1:v][2:v]concat=n=3:v=1:a=0[v]",
                    "-map",
                    "[v]",
                    "-map",
                    "3:a",
                    "-map",
                    "4:a",
                    "-c:v",
                    "libx264",
                    "-g",
                    "12",
                    "-sc_threshold",
                    "0",
                    "-c:a",
                    "pcm_s16le",
                    self.path,
                ]
            )
        )
        self.hash = media.digest(self.path)
        self.doc = scene.create(self.path)
        work = self.root / "work"
        work.mkdir()
        scene.prepare(dict(id=self.doc["id"]), work)
        self.doc = scene.load(self.doc["id"])

    def edit(self, operation, **data):
        result = scene.edit(
            dict(
                id=self.doc["id"],
                revision=self.doc["revision"],
                operation=operation,
                **data,
            )
        )
        self.doc = scene.load(self.doc["id"])
        return result

    def test_index_edit_undo_reanalysis_preserves_manual(self):
        self.assertEqual(self.doc["meta"]["frameCount"], 36)
        self.assertAlmostEqual(scene.at(self.doc, 12), 1, places=2)
        self.edit("cut", frame=11)
        self.edit("undo")
        self.assertEqual(scene.clips(self.doc)[0]["endFrame"], 36)
        self.edit("redo")
        self.assertEqual(len(scene.clips(self.doc)), 2)
        work = self.root / "detect"
        work.mkdir()
        result = scene.detect(
            dict(id=self.doc["id"], engine="ffmpeg", threshold=8, minimum=0.4), work
        )
        self.doc = scene.load(self.doc["id"])
        self.assertTrue(
            any(
                c["frame"] == 11 and c["kind"] == "manual"
                for c in self.doc["state"]["cuts"]
            )
        )
        self.assertTrue(
            any(
                c["status"] == "suggested" and c["frame"] == 24
                for c in self.doc["state"]["cuts"]
            ),
            result,
        )
        # Rejected suggestions remain rejected across reanalysis.
        cut = next(c for c in self.doc["state"]["cuts"] if c["status"] == "suggested")
        self.edit("remove_cut", cut=cut["id"])
        scene.detect(dict(id=self.doc["id"], threshold=8, minimum=0.4), work)
        again = scene.load(self.doc["id"])
        self.assertTrue(
            any(
                c["id"] == cut["id"] and c["status"] == "rejected"
                for c in again["state"]["cuts"]
            )
        )
        self.assertEqual(media.digest(self.path), self.hash)

    def test_selected_accurate_export_audio_manifest_and_collision(self):
        self.edit("cut", frame=12)
        self.edit("cut", frame=24)
        self.edit("select", selected=["12:24"])
        options = dict(mode="accurate", combine=True, timeline=True)
        review = scene_export.review(
            dict(id=self.doc["id"], revision=self.doc["revision"], options=options)
        )
        self.assertEqual(len(review["clips"]), 1)
        work = self.root / "export"
        work.mkdir()
        result = scene_export.export(
            dict(id=self.doc["id"], revision=self.doc["revision"], options=options),
            work,
            lambda p: None,
        )
        folder = Path(result["output"])
        manifest = json.loads((folder / "scenes.json").read_text())
        out = folder / manifest["clips"][0]["files"][0]
        self.assertEqual(
            len([s for s in media.probe(out)["streams"] if s["codec_type"] == "audio"]),
            2,
        )
        count = json.loads(
            sp.check_output(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-count_frames",
                    "-select_streams",
                    "v:0",
                    "-show_entries",
                    "stream=nb_read_frames",
                    "-of",
                    "json",
                    out,
                ]
            )
        )["streams"][0]["nb_read_frames"]
        self.assertEqual(int(count), 12)
        self.assertEqual(manifest["clips"][0]["startFrame"], 12)
        self.assertTrue((folder / "timeline.edl").is_file())
        self.assertTrue((folder / "timeline.fcpxml").is_file())
        self.assertTrue((folder / "combined.mkv").is_file())
        destination = self.root / "published"
        destination.mkdir()
        (destination / folder.name).mkdir()
        (destination / folder.name / "keep.txt").write_text("keep")
        exported = Path(publish(folder, destination))
        self.assertEqual(exported.name, folder.name + " (1)")
        self.assertEqual((destination / folder.name / "keep.txt").read_text(), "keep")
        self.assertEqual(media.digest(self.path), self.hash)

    def test_keyframe_review_selection_and_character_unknowns(self):
        self.edit("cut", frame=15)
        self.edit("cut", frame=22)
        self.edit("character_add", name="Character A")
        key = self.doc["state"]["characters"][0]["id"]
        self.edit("assign", start=15, end=22, characters=[key])
        self.edit("select", selected=["15:22", "22:36"])
        rows = scene_export.review(
            dict(
                id=self.doc["id"],
                revision=self.doc["revision"],
                options=dict(mode="copy", characters=True),
            )
        )["clips"]
        self.assertLessEqual(rows[0]["actualStartFrame"], 15)
        self.assertGreaterEqual(rows[0]["actualEndFrame"], 22)
        self.assertTrue(rows[0]["files"][0].startswith("Character A/"))
        self.assertTrue(rows[1]["files"][0].startswith("Unidentified/"))
        with self.assertRaises(ValueError):
            scene.edit(dict(id=self.doc["id"], revision=-1, operation="cut", frame=2))
        with self.assertRaises(ValueError):
            scene_export.review(
                dict(
                    id=self.doc["id"],
                    revision=self.doc["revision"],
                    options=dict(mode="copy", template="same"),
                )
            )

    def test_vfr_position_and_external_source_guard(self):
        path = self.root / "vfr.mkv"
        media.run(
            media.ffmpeg(
                [
                    "-i",
                    self.path,
                    "-vf",
                    "select='not(mod(n,2))+not(mod(n,5))'",
                    "-fps_mode",
                    "vfr",
                    "-c:v",
                    "libx264",
                    "-an",
                    path,
                ]
            )
        )
        doc = scene.create(path)
        work = self.root / "vfr-work"
        work.mkdir()
        scene.prepare(dict(id=doc["id"]), work)
        doc = scene.load(doc["id"])
        with scene.frames(doc["id"]) as c:
            times = [r[0] for r in c.execute("SELECT t FROM frames ORDER BY n")]
        self.assertGreater(len({round(b - a, 2) for a, b in zip(times, times[1:])}), 1)
        for i, t in enumerate(times):
            self.assertEqual(scene.nearest(doc, t + 0.000001), i)
        path.write_bytes(path.read_bytes() + b"changed")
        with self.assertRaisesRegex(ValueError, "Source changed"):
            scene.edit(dict(id=doc["id"], revision=0, operation="cut", frame=2))

    def test_expired_preview_cleanup_preserves_project_history_and_face_references(
        self,
    ):
        import time

        root = scene.directory(self.doc["id"])
        faces = root / "faces"
        faces.mkdir()
        keep = faces / ("a" * 32 + ".jpg")
        unused = faces / ("b" * 32 + ".jpg")
        keep.write_bytes(b"fixture")
        unused.write_bytes(b"fixture")
        self.doc["state"]["characters"] = [
            dict(id="character", name="Label", thumbnail="faces/" + keep.name)
        ]
        scene.save(self.doc)
        old = time.time() - 10 * 86400
        for path in [keep, unused, root / "proxy.mp4"]:
            os.utime(path, (old, old))
        scene.cleanup()
        self.assertTrue(keep.exists())
        self.assertFalse(unused.exists())
        self.assertTrue((root / "frames.sqlite").is_file())
        loaded = scene.api(dict(action="load", id=self.doc["id"]))
        self.assertFalse(loaded["previewAvailable"])
        self.assertEqual(loaded["state"]["characters"][0]["name"], "Label")
