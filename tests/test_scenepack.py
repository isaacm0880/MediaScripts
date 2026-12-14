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
        for n in (1, 9):
            scene.edit(
                dict(id=doc["id"], revision=doc["revision"], operation="cut", frame=n)
            )
            doc = scene.load(doc["id"])
        scene.edit(
            dict(
                id=doc["id"],
                revision=doc["revision"],
                operation="select",
                selected=["1:9"],
            )
        )
        doc = scene.load(doc["id"])
        rendered = self.root / "vfr-export"
        rendered.mkdir()
        result = scene_export.export(
            dict(id=doc["id"], revision=doc["revision"], options=dict(mode="accurate")),
            rendered,
            lambda p: None,
        )
        self.assertEqual(media.decode(next(Path(result["output"]).glob("*.mkv"))), 8)
        path.write_bytes(path.read_bytes() + b"changed")
        with self.assertRaisesRegex(ValueError, "Source changed"):
            scene.edit(dict(id=doc["id"], revision=doc["revision"], operation="cut", frame=2))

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

    def test_gradual_transition_suggestions_and_exact_before_after_frames(self):
        for frame, color in [(11, "red"), (12, "blue")]:
            thumb = scene.thumbnail(self.doc["id"], frame)
            pixel = sp.check_output(
                ["magick", thumb, "-format", "%[pixel:p{10,10}]", "info:"]
            ).decode()
            if color == "red":
                self.assertRegex(pixel, r"(25[0-5]|24\d),[0-9],")
            else:
                self.assertRegex(pixel, r"[0-9],[0-9],(25[0-5]|24\d)")
        source = self.root / "dissolve.mkv"
        media.run(
            media.ffmpeg(
                [
                    "-f",
                    "lavfi",
                    "-i",
                    "color=red:s=160x90:r=12:d=2",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=blue:s=160x90:r=12:d=2",
                    "-filter_complex",
                    "[0:v][1:v]xfade=transition=fade:duration=0.5:offset=1.5[v]",
                    "-map",
                    "[v]",
                    "-c:v",
                    "libx264",
                    source,
                ]
            )
        )
        doc = scene.create(source)
        work = self.root / "transition"
        work.mkdir()
        scene.prepare(dict(id=doc["id"]), work)
        detect_work = self.root / "transition-detect"
        detect_work.mkdir()
        scene.detect(dict(id=doc["id"], threshold=5, minimum=0.3), detect_work)
        doc = scene.load(doc["id"])
        self.assertTrue(
            any(
                "transition" in c["kind"] and 1.4 < scene.at(doc, c["frame"]) < 2.1
                for c in doc["state"]["cuts"]
            ),
            doc["state"]["cuts"],
        )

    def test_stream_copy_export_retains_original_packet_payload(self):
        self.edit("select", selected=["0:36"])
        work = self.root / "copy-export"
        work.mkdir()
        result = scene_export.export(
            dict(
                id=self.doc["id"],
                revision=self.doc["revision"],
                options=dict(mode="copy"),
            ),
            work,
            lambda p: None,
        )
        folder = Path(result["output"])
        out = next(folder.glob("*.mkv"))

        def packet_hash(path, stream):
            return sp.check_output(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-i",
                    path,
                    "-map",
                    stream,
                    "-c",
                    "copy",
                    "-f",
                    "hash",
                    "-",
                ]
            )

        for stream in ("0:v:0", "0:a:0", "0:a:1"):
            self.assertEqual(packet_hash(out, stream), packet_hash(self.path, stream))
        self.assertEqual(media.digest(self.path), self.hash)

    def test_disposable_4k_proxy_and_nonzero_timestamps(self):
        source = self.root / "4k-offset.mkv"
        media.run(
            media.ffmpeg(
                [
                    "-f",
                    "lavfi",
                    "-i",
                    "color=red:s=3840x2160:r=12:d=1",
                    "-f",
                    "lavfi",
                    "-i",
                    "sine=d=1",
                    "-map",
                    "0:v",
                    "-map",
                    "1:a",
                    "-vf",
                    "setpts=PTS+2/TB",
                    "-af",
                    "asetpts=PTS+2/TB",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "ultrafast",
                    "-c:a",
                    "pcm_s16le",
                    source,
                ]
            )
        )
        doc = scene.create(source)
        work = self.root / "4k-work"
        work.mkdir()
        scene.prepare(dict(id=doc["id"]), work)
        doc = scene.load(doc["id"])
        self.assertEqual(doc["meta"]["frameCount"], 12)
        self.assertAlmostEqual(doc["meta"]["firstPTS"], 2, places=2)
        proxy = media.probe(scene.directory(doc["id"]) / "proxy.mp4")
        self.assertEqual(
            (proxy["video"]["width"], proxy["video"]["height"]), (960, 540)
        )
        self.assertLess(proxy["duration"], 1.2)

    def test_middle_copy_has_exact_video_range_and_synchronised_aac_click(self):
        import array

        source = self.root / "sync.mkv"
        media.run(
            media.ffmpeg(
                [
                    "-f",
                    "lavfi",
                    "-i",
                    "testsrc2=s=160x90:r=12:d=3",
                    "-f",
                    "lavfi",
                    "-i",
                    "aevalsrc=exprs='if(between(t,1.25,1.31),sin(2*PI*200*t),0)':s=44100:d=3",
                    "-map",
                    "0:v",
                    "-map",
                    "1:a",
                    "-c:v",
                    "libx264",
                    "-g",
                    "12",
                    "-sc_threshold",
                    "0",
                    "-c:a",
                    "aac",
                    source,
                ]
            )
        )
        doc = scene.create(source)
        work = self.root / "sync-work"
        work.mkdir()
        scene.prepare(dict(id=doc["id"]), work)
        doc = scene.load(doc["id"])
        for frame in (12, 24):
            scene.edit(
                dict(
                    id=doc["id"], revision=doc["revision"], operation="cut", frame=frame
                )
            )
            doc = scene.load(doc["id"])
        scene.edit(
            dict(
                id=doc["id"],
                revision=doc["revision"],
                operation="select",
                selected=["12:24"],
            )
        )
        doc = scene.load(doc["id"])
        export_work = self.root / "sync-export"
        export_work.mkdir()
        result = scene_export.export(
            dict(id=doc["id"], revision=doc["revision"], options=dict(mode="copy")),
            export_work,
            lambda p: None,
        )
        out = next(Path(result["output"]).glob("*.mkv"))
        self.assertEqual(media.decode(out), 12)

        def onset(path):
            meta = media.probe(path)
            audio = next(s for s in meta["streams"] if s["codec_type"] == "audio")
            video = next(s for s in meta["streams"] if s["codec_type"] == "video")
            raw = sp.check_output(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-i",
                    path,
                    "-map",
                    "0:a:0",
                    "-ac",
                    "1",
                    "-ar",
                    "1000",
                    "-f",
                    "f32le",
                    "-",
                ]
            )
            samples = array.array("f", raw)
            index = next(i for i, v in enumerate(samples) if abs(v) > 0.15)
            return (
                float(audio.get("start_time", 0))
                + index / 1000
                - float(video.get("start_time", 0))
            )

        self.assertAlmostEqual(onset(out), onset(source) - 1, delta=0.03)

    def test_coappearance_distinguishes_together_from_alternating_appearances(self):
        self.doc["state"]["characters"] = [
            dict(id="a", name="A"),
            dict(id="b", name="B"),
        ]
        self.doc["state"]["observations"] = [
            dict(id="1", frame=2, character="a"),
            dict(id="2", frame=10, character="b"),
        ]
        clip = scene.clips(self.doc)[0]
        self.assertEqual(clip["characters"], ["a", "b"])
        self.assertEqual(clip["coappearances"], [])
        self.doc["state"]["observations"][1]["frame"] = 2
        self.assertEqual(set(scene.clips(self.doc)[0]["coappearances"][0]), {"a", "b"})
