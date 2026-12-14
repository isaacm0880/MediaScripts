"""Every Video Workbench renderer exercised with disposable synthetic inputs."""

import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib/dashboard"))
import video_tools as video
import video_common as media


class Utilities(unittest.TestCase):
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
        self.source = self.root / "source's [test].mkv"
        self.srt = self.root / "words.srt"
        self.srt.write_text(
            "1\n00:00:00,100 --> 00:00:02,000\n你好 🌍\n", encoding="utf8"
        )
        media.run(
            media.ffmpeg(
                [
                    "-f",
                    "lavfi",
                    "-i",
                    "testsrc2=s=320x180:r=12:d=4",
                    "-f",
                    "lavfi",
                    "-i",
                    "sine=f=440:d=4",
                    "-f",
                    "lavfi",
                    "-i",
                    "sine=f=880:d=4",
                    "-i",
                    self.srt,
                    "-map",
                    "0:v",
                    "-map",
                    "1:a",
                    "-map",
                    "2:a",
                    "-map",
                    "3:s",
                    "-c:v",
                    "libx264",
                    "-g",
                    "12",
                    "-c:a",
                    "aac",
                    "-c:s",
                    "srt",
                    self.source,
                ]
            )
        )
        self.original = media.digest(self.source)
        self.count = 0

    def render(self, operation, **options):
        self.count += 1
        plan = video.review(
            dict(path=str(self.source), operation=operation, options=options)
        )
        work = self.root / f"work-{self.count}"
        work.mkdir()
        result = video.process(dict(id=plan["id"]), work, lambda p: None)
        self.assertEqual(media.digest(self.source), self.original)
        if result["output"]:
            folder = Path(result["output"])
            self.assertTrue((folder / "operation.json").is_file())
            return folder
        return result

    def test_stream_management_join_and_remux_copy_integrity(self):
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

        before = packet_hash(self.source, "0:v:0")
        for op, options in [
            ("remux", dict(container="mkv")),
            (
                "tracks",
                dict(audio="1,0", subtitles="all", language="jpn", defaultAudio=1),
            ),
            ("replace_audio", dict(extra=str(self.source), keepAudio=False)),
            ("embed_subtitle", dict(extra=str(self.srt), language="fra")),
        ]:
            with self.subTest(operation=op):
                folder = self.render(op, **options)
                out = next(folder.glob("*.mkv"))
                self.assertEqual(packet_hash(out, "0:v:0"), before)
                if op == "tracks":
                    self.assertEqual(
                        packet_hash(out, "0:a:0"), packet_hash(self.source, "0:a:1")
                    )
                if op == "embed_subtitle":
                    self.assertEqual(
                        sum(
                            s["codec_type"] == "subtitle"
                            for s in media.probe(out)["streams"]
                        ),
                        2,
                    )
        folder = self.render("join", paths=str(self.source))
        self.assertGreater(media.probe(next(folder.glob("*.mkv")))["duration"], 7.8)
        folder = self.render("extract_subtitle", subtitle=0, format="srt")
        self.assertIn("你好", next(folder.glob("*.srt")).read_text())

    def test_encoding_size_speed_stabilisation_recovery_and_presets(self):
        cases = [
            ("compress", dict(size=0.3, audioK=64)),
            ("speed", dict(speed=2, pitch=3)),
            ("stabilise", dict(shake=3, smooth=5)),
            ("recover", {}),
            ("proxy", dict(width=160, fps="25", hardware=True)),
            ("cfr", dict(fps="24")),
            ("social", dict(preset="portrait", fps="24")),
        ]
        for op, options in cases:
            with self.subTest(operation=op):
                folder = self.render(op, **options)
                out = next(p for p in folder.iterdir() if p.suffix in (".mkv", ".mp4"))
                meta = media.probe(out)
                self.assertEqual(
                    sum(s["codec_type"] == "audio" for s in meta["streams"]), 2
                )
                if op == "compress":
                    self.assertLessEqual(out.stat().st_size, int(0.3 * 1048576))
                if op == "speed":
                    self.assertLess(meta["duration"], 2.2)
                if op == "proxy":
                    self.assertEqual(meta["video"]["width"], 160)
                if op == "cfr":
                    self.assertEqual(meta["video"]["avg_frame_rate"], "24/1")
                if op == "social":
                    self.assertEqual(
                        (meta["video"]["width"], meta["video"]["height"]), (1080, 1920)
                    )

    def test_images_animations_lut_aspect_and_diagnostics(self):
        for op, options in [
            ("frames", dict(start=0, end=2, interval=0.5, count=4)),
            ("contact", dict(start=0, end=2, columns=2, rows=2, width=80)),
            ("gif", dict(start=0, end=1, width=100, fps=4)),
            ("webp", dict(start=0, end=1, width=100, fps=4)),
        ]:
            with self.subTest(operation=op):
                folder = self.render(op, **options)
                if op == "frames":
                    self.assertEqual(len(list(folder.glob("*.png"))), 4)
        cube = self.root / "identity.cube"
        cube.write_text(
            "LUT_3D_SIZE 2\nDOMAIN_MIN 0 0 0\nDOMAIN_MAX 1 1 1\n0 0 0\n1 0 0\n0 1 0\n1 1 0\n0 0 1\n1 0 1\n0 1 1\n1 1 1\n"
        )
        for op, options in [
            ("lut", dict(extra=str(cube), time=1)),
            ("aspect", dict(ratio="9/16", time=1)),
        ]:
            result = self.render(op, **options)
            self.assertEqual(len(result["assets"]), 2)
            self.assertTrue(
                all(
                    (video.home() / url.split("/")[2] / url.split("/")[3]).is_file()
                    for url in result["assets"]
                )
            )
        folder = self.render("diagnostics")
        self.assertTrue(json.loads((folder / "report.json").read_text())["decodable"])
        folder = self.render("compatibility")
        self.assertEqual(
            json.loads((folder / "report.json").read_text())["suggestedSettings"][
                "video"
            ],
            "dnxhr_hq",
        )

    def test_lrc_unicode_markers_invalid_and_stale_plans(self):
        lrc = self.root / "lyrics.lrc"
        lrc.write_text(
            "[offset:100]\n[00:00.100]<00:00.100>你好 <00:00.200>世界\n[00:01.000]مرحبا 🌍"
        )
        plan = video.review(dict(path=str(lrc), operation="lrc", options=dict(tail=2)))
        work = self.root / "lrc-work"
        work.mkdir()
        result = video.process(dict(id=plan["id"]), work, lambda p: None)
        out = next(Path(result["output"]).glob("*.srt")).read_text()
        self.assertIn("00:00:00,200 --> 00:00:01,100", out)
        self.assertIn("مرحبا 🌍", out)
        folder = self.render("beats", audioTrack=0, sensitivity=2, separation=0.2)
        self.assertTrue((folder / "resolve-beats.lua").is_file())
        self.assertIn("AddMarker", (folder / "resolve-beats.lua").read_text())
        import shutil

        if shutil.which("lua"):
            sp.run(
                ["lua", "-e", "assert(loadfile(os.getenv('MEDIA_TEST_LUA_FILE')))"],
                env=dict(
                    os.environ, MEDIA_TEST_LUA_FILE=str(folder / "resolve-beats.lua")
                ),
                check=True,
            )
        with self.assertRaises(ValueError):
            video.review(
                dict(
                    path=str(self.source),
                    operation="compress",
                    options=dict(size=0.0001),
                )
            )
        plan = video.review(dict(path=str(self.source), operation="remux", options={}))
        self.source.write_bytes(self.source.read_bytes() + b"changed")
        with self.assertRaisesRegex(ValueError, "Source changed"):
            video.load(plan["id"])

    def test_synthetic_click_beat_timing_and_invalid_decode_report(self):
        click = self.root / "clicks.mkv"
        media.run(
            media.ffmpeg(
                [
                    "-f",
                    "lavfi",
                    "-i",
                    "color=s=160x90:r=12:d=3",
                    "-f",
                    "lavfi",
                    "-i",
                    "aevalsrc=exprs='if(lt(mod(t,0.5),0.03),sin(2*PI*1000*t),0)':s=11025:d=3",
                    "-map",
                    "0:v",
                    "-map",
                    "1:a",
                    "-c:v",
                    "libx264",
                    "-c:a",
                    "pcm_s16le",
                    click,
                ]
            )
        )
        folder = self.root / "markers"
        folder.mkdir()
        times = video.beats(
            media.probe(click), dict(sensitivity=2, separation=0.2), folder
        )
        self.assertGreaterEqual(len(times), 5)
        for expected in (0.5, 1, 1.5, 2, 2.5):
            self.assertTrue(any(abs(t - expected) < 0.05 for t in times), times)
        music = self.root / "click-music.flac"
        media.run(media.ffmpeg(["-i", click, "-map", "0:a:0", "-c:a", "flac", music]))
        plan = video.review(dict(path=str(music), operation="beats", options={}))
        music_work = self.root / "music-markers"
        music_work.mkdir()
        result = video.process(dict(id=plan["id"]), music_work, lambda p: None)
        self.assertTrue((Path(result["output"]) / "beats.csv").is_file())
        corrupt = self.root / "invalid.mkv"
        corrupt.write_bytes(b"not a movie")
        plan = video.review(
            dict(path=str(corrupt), operation="diagnostics", options={})
        )
        work = self.root / "invalid-work"
        work.mkdir()
        result = video.process(dict(id=plan["id"]), work, lambda p: None)
        self.assertFalse(
            json.loads((Path(result["output"]) / "report.json").read_text())[
                "decodable"
            ]
        )

    def test_expired_review_assets_keep_active_queue_plans(self):
        import time

        plan = video.review(dict(path=str(self.source), operation="remux", options={}))
        path = video.home() / (plan["id"] + ".json")
        old = time.time() - 20 * 86400
        os.utime(path, (old, old))
        video.cleanup(active=[plan["id"]])
        self.assertTrue(path.exists())
        video.cleanup()
        self.assertFalse(path.exists())
        self.assertEqual(media.digest(self.source), self.original)
