"""Disposable five-format artwork, Unicode lyrics and sidecar recovery tests."""

import base64
import io
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib/dashboard"))
import music
import music_art as art
import music_enrich as enrich
import music_lyrics as lyrics
import music_sidecars as sides


class Enrichment(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        env = patch.dict(os.environ, XDG_STATE_HOME=str(self.root / "state"))
        env.start()
        self.addCleanup(env.stop)

    def tone(self, ext="flac", name="tone"):
        p = self.root / (name + "." + ext)
        sp.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "sine=d=0.05",
                "-metadata",
                "title=Song",
                "-metadata",
                "artist=Artist",
                "-metadata",
                "album=Album",
                p,
            ],
            check=True,
        )
        return p

    def image(self, name, color="red", size="800x600", fmt="png"):
        p = self.root / (name + "." + fmt)
        sp.run(["magick", "-size", size, "xc:" + color, p], check=True)
        return art.store(p.read_bytes())

    def test_multiple_images_reorder_replace_preserve_and_restore_five_formats(self):
        front = self.image("front")
        back = self.image("back", "blue", "80x90", "jpg")
        book = self.image("book", "green")
        replacement = self.image("new", "yellow", "1000x1000")
        for ext in ("mp3", "flac", "m4a", "ogg", "opus"):
            with self.subTest(ext=ext):
                p = self.tone(ext)
                music.save_tags(
                    p, {"composer": ["Keep this"], "PRIVATE": ["Unicode 日本語"]}
                )
                art.edit(
                    p,
                    dict(
                        operations=[
                            dict(
                                op="add",
                                asset=a["asset"],
                                type=3 if ext == "m4a" else t,
                            )
                            for a, t in ((front, 3), (back, 4), (book, 5))
                        ]
                    ),
                )
                original = music.filehash(p)
                audio = music.audiohash(p)
                old = art.pictures(p)
                music.scan(self.root)
                request = dict(
                    operations=[
                        dict(op="remove", id=old[1]["id"]),
                        dict(op="move", id=old[2]["id"], to=0),
                        dict(
                            op="replace",
                            id=old[0]["id"],
                            asset=replacement["asset"],
                            type=3,
                        ),
                    ]
                )
                plan = music.plan(dict(paths=[str(p)], changes={}, art=request))
                music.execute(plan["id"])
                new = art.pictures(p)
                self.assertEqual(len(new), 2)
                self.assertEqual(new[0]["data"], old[2]["data"])
                self.assertEqual(new[1]["data"], art.asset(replacement["asset"]))
                self.assertEqual(music.audiohash(p), audio)
                self.assertEqual(music.read(p)[0]["composer"], ["Keep this"])
                self.assertEqual(
                    music.read(p)[0].get("PRIVATE", music.read(p)[0].get("private")),
                    ["Unicode 日本語"],
                )
                music.undo(music.api(dict(action="history"))["rows"][0]["id"])
                self.assertEqual(music.filehash(p), original)

    def test_preserve_resolution_crop_and_format(self):
        image = self.image("large", size="1300x700")
        preview = art.prepare(dict(asset=image["asset"]))
        self.assertEqual(preview["asset"], image["asset"])
        self.assertEqual((preview["width"], preview["height"]), (1300, 700))
        crop = art.prepare(
            dict(
                asset=image["asset"],
                crop=dict(x=1, y=0, zoom=2),
                width=250,
                format="jpeg",
                quality=80,
            )
        )
        self.assertEqual(
            (crop["width"], crop["height"], crop["format"]), (250, 250, "JPEG")
        )
        self.assertEqual(art.info(art.asset(image["asset"]))["width"], 1300)

        pattern = self.root / "pattern.png"
        sp.run(
            [
                "magick",
                "-size",
                "800x400",
                "xc:red",
                "-fill",
                "blue",
                "-draw",
                "rectangle 400,0 799,399",
                pattern,
            ],
            check=True,
        )
        source = art.store(pattern.read_bytes())
        colors = []
        for x in (0, 1):
            cropped = art.prepare(
                dict(asset=source["asset"], crop=dict(x=x, y=0, zoom=1), format="png")
            )
            file = self.root / f"crop-{x}.png"
            file.write_bytes(art.asset(cropped["asset"]))
            colors.append(
                sp.check_output(["magick", file, "-format", "%[pixel:p{0,0}]", "info:"])
            )
        self.assertNotEqual(*colors)

    def test_unicode_enhanced_lrc_and_parser_validation(self):
        raw = "[ar:日本語 الفنان]\n[offset:100]\n[00:01.000]<00:01.000>你好 <00:01.500>世界\n[00:02.000]مرحبا 🌍"
        parsed = lyrics.validate(raw)
        self.assertTrue(parsed["enhanced"])
        self.assertEqual(parsed["lines"][0]["time"], 1.1)
        self.assertEqual(parsed["lines"][0]["words"][1]["time"], 1.6)
        for bad in (
            "[00:99]bad",
            "[00:03]late\n[00:01]early",
            "[00:01]<00:00.5>early",
            "[00:01]<00:03>a<00:02>b",
            "[offset:-2000]\n[00:01]negative",
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                lyrics.validate(bad)
        lyrics.validate("[00:01][00:03]repeat\n[00:02]between")
        for ext in ("mp3", "flac", "m4a", "ogg", "opus"):
            p = self.tone(ext)
            music.scan(self.root)
            before = music.filehash(p)
            audio = music.audiohash(p)
            plan = music.plan(
                dict(
                    paths=[str(p)],
                    changes={"lyrics": ["你好\nمرحبا 🌍"], "syncedlyrics": [raw]},
                )
            )
            music.execute(plan["id"])
            read = lyrics.read(p)
            self.assertEqual(read["plain"], "你好\nمرحبا 🌍")
            self.assertEqual(read["synced"], raw)
            self.assertEqual(music.audiohash(p), audio)
            music.undo(music.api(dict(action="history"))["rows"][0]["id"])
            self.assertEqual(music.filehash(p), before)

    def test_sidecar_collision_explicit_replace_and_complete_undo(self):
        p = self.tone()
        image = self.image("front")
        lrc = p.with_suffix(".lrc")
        lrc.write_text("[00:00]Old 日本語", encoding="utf8")
        cover = self.root / "folder.jpg"
        sp.run(["magick", "-size", "10x10", "xc:blue", cover], check=True)
        old_cover = cover.read_bytes()
        old_lrc = lrc.read_bytes()
        original = music.filehash(p)
        music.scan(self.root)
        specs = [
            dict(name="{stem}.lrc", text="[00:01]New مرحبا", kind="lyrics"),
            dict(name="folder.jpg", asset=image["asset"], kind="artwork"),
        ]
        with self.assertRaisesRegex(ValueError, "already exists"):
            music.plan(dict(paths=[str(p)], changes={}, sidecars={str(p): specs}))
        for spec in specs:
            spec["overwrite"] = True
        plan = music.plan(
            dict(paths=[str(p)], changes={"lyrics": ["New"]}, sidecars={str(p): specs})
        )
        music.execute(plan["id"])
        history = music.api(dict(action="history"))["rows"][0]
        self.assertNotEqual(cover.read_bytes(), old_cover)
        self.assertEqual(art.info(cover.read_bytes())["format"], "JPEG")
        lrc.write_text("External edit")
        changed = music.filehash(p)
        with self.assertRaisesRegex(ValueError, "externally changed"):
            music.undo(history["id"])
        self.assertEqual(music.filehash(p), changed)
        lrc.write_text("[00:01]New مرحبا", encoding="utf8")
        music.undo(history["id"])
        self.assertEqual(music.filehash(p), original)
        self.assertEqual(lrc.read_bytes(), old_lrc)
        self.assertEqual(cover.read_bytes(), old_cover)

    def test_sidecar_failure_and_new_sidecar_cleanup(self):
        p = self.tone()
        music.scan(self.root)
        original = music.filehash(p)
        specs = [
            dict(name="one.lrc", text="[00:01]one", kind="lyrics"),
            dict(name="two.lrc", text="[00:02]two", kind="lyrics"),
        ]
        plan = music.plan(
            dict(
                paths=[str(p)],
                changes={"lyrics": ["Changed"]},
                sidecars={str(p): specs},
            )
        )
        real = sides.publish
        calls = []

        def fail(spec):
            calls.append(spec)
            if len(calls) == 2:
                raise OSError("Disk full")
            real(spec)

        with (
            patch.object(sides, "publish", side_effect=fail),
            self.assertRaises(OSError),
        ):
            music.execute(plan["id"])
        self.assertTrue((self.root / "one.lrc").exists())
        music.undo(music.api(dict(action="history"))["rows"][0]["id"])
        self.assertEqual(music.filehash(p), original)
        self.assertFalse((self.root / "one.lrc").exists())
        self.assertFalse((self.root / "two.lrc").exists())

    def test_batch_sidecar_dedup_locks_and_external_modification(self):
        p = self.tone(name="one")
        q = self.tone(name="two")
        image = self.image("cover")
        music.scan(self.root)
        specs = {
            str(track): [dict(name="shared.png", asset=image["asset"], kind="artwork")]
            for track in (p, q)
        }
        plan = music.plan(dict(paths=[str(p), str(q)], changes={}, sidecars=specs))
        self.assertEqual(sum(len(r.get("sidecars", [])) for r in plan["rows"]), 1)
        music.execute(plan["id"])
        self.assertEqual(
            (self.root / "shared.png").read_bytes(), art.asset(image["asset"])
        )
        music.scan(self.root)
        plan = music.plan(
            dict(
                paths=[str(p)],
                changes={"lyrics": ["New"]},
                sidecars={
                    str(p): [dict(name="new.lrc", text="[00:01]New", kind="lyrics")]
                },
            )
        )
        before = music.filehash(p)
        (self.root / "new.lrc").write_text("external")
        with self.assertRaisesRegex(ValueError, "externally changed"):
            music.execute(plan["id"])
        self.assertEqual(music.filehash(p), before)
        music.settings({"locks": ["lyrics", "artwork"]})
        plan = music.plan(
            dict(
                paths=[str(p)],
                changes={"lyrics": ["Blocked"], "syncedlyrics": ["[00:01]Blocked"]},
                art=dict(operations=[dict(op="add", asset=image["asset"])]),
                sidecars={
                    str(p): [
                        dict(name="locked.lrc", text="[00:01]Blocked", kind="lyrics")
                    ]
                },
            )
        )
        self.assertEqual(plan["rows"][0]["changes"], {})
        self.assertNotIn("art", plan["rows"][0])
        self.assertNotIn("sidecars", plan["rows"][0])

    def test_enrichment_reports_offline_fixtures_and_no_writes(self):
        p = self.tone(name="one")
        q = self.tone(name="two")
        low = self.image("low", size="60x60")
        art.edit(
            p,
            dict(
                operations=[
                    dict(op="add", asset=low["asset"], type=3),
                    dict(op="add", asset=low["asset"], type=3),
                ]
            ),
        )
        music.scan(self.root)
        before = {str(x): music.filehash(x) for x in (p, q)}
        with patch("music_providers.api") as provider:
            result = enrich.scan([str(p), str(q)])
            provider.assert_not_called()
        rows = enrich.api(dict(action="enrichment_report", id=result["review"]))["rows"]
        self.assertIn("low_resolution_artwork", rows[0]["issues"])
        self.assertIn("duplicate_artwork", rows[0]["issues"])
        self.assertIn("missing_artwork", rows[1]["issues"])
        self.assertTrue(all("inconsistent_album_artwork" in r["issues"] for r in rows))

        def fixture(d):
            if d["action"] == "search":
                return {"releases": [{"id": "11111111-1111-1111-1111-111111111111"}]}
            if d["action"] == "artwork":
                return {
                    "images": [
                        {
                            "image": "https://archive.org/full.jpg",
                            "front": True,
                            "types": ["Front"],
                        }
                    ]
                }
            if d["action"] == "lyrics":
                return [
                    dict(
                        trackName="Song",
                        artistName="Artist",
                        instrumental=False,
                        plainLyrics="你好",
                        syncedLyrics="[00:01]你好",
                    )
                ]
            raise AssertionError(d)

        with patch("music_providers.api", side_effect=fixture):
            result = enrich.scan([str(p), str(q)], online=True)
        rows = enrich.api(dict(action="enrichment_report", id=result["review"]))["rows"]
        self.assertTrue(
            all(any(s["kind"] == "lyrics" for s in r["suggestions"]) for r in rows)
        )
        self.assertTrue(
            all(any(s["kind"] == "artwork" for s in r["suggestions"]) for r in rows)
        )
        self.assertEqual({str(x): music.filehash(x) for x in (p, q)}, before)
        self.assertEqual(music.api(dict(action="history"))["rows"], [])

    def test_structured_lyrics_and_commons_provider_metadata(self):
        import music_providers as provider

        with patch.object(
            provider, "request", return_value=[dict(duration=150), dict(duration=100)]
        ) as call:
            result = provider.api(
                dict(
                    action="lyrics",
                    track_name="Song",
                    artist_name="Artist",
                    album_name="Album",
                    duration=100,
                )
            )
            self.assertEqual(result[0]["durationDifference"], 0)
            self.assertEqual(
                call.call_args.args[1],
                dict(track_name="Song", artist_name="Artist", album_name="Album"),
            )
        response = {
            "query": {
                "pages": {
                    "1": {
                        "title": "Artist photo",
                        "imageinfo": [
                            dict(
                                url="https://upload.wikimedia.org/a.jpg",
                                width=1000,
                                height=900,
                                size=123,
                                mime="image/jpeg",
                                extmetadata={
                                    "LicenseShortName": {"value": "CC BY 4.0"},
                                    "Artist": {"value": "<b>Creator</b>"},
                                },
                            )
                        ],
                    }
                }
            }
        }
        with patch.object(provider, "request", return_value=response):
            image = provider.api(dict(action="commons_art", query="Artist"))["images"][
                0
            ]
            self.assertEqual(image["attribution"], "Creator")
            self.assertEqual(image["width"], 1000)
        with self.assertRaises(ValueError):
            provider.public_url("https://127.0.0.1/image.jpg")
        with self.assertRaises(ValueError):
            provider.public_url("file:///tmp/image.jpg")

    def test_native_sylt_is_read_and_preserved(self):
        from mutagen.id3 import ID3, SYLT

        p = self.tone("mp3")
        raw = ID3(p)
        raw.add(
            SYLT(
                encoding=3,
                lang="jpn",
                format=2,
                type=1,
                desc="Original",
                text=[("日本語", 200), ("مرحبا", 700)],
            )
        )
        raw.save(p)
        self.assertIn("[00:00.200]日本語", lyrics.read(p)["synced"])
        old = ID3(p).getall("SYLT")[0]
        music.scan(self.root)
        plan = music.plan(
            dict(paths=[str(p)], changes={"syncedlyrics": ["[00:01]New 日本語"]})
        )
        music.execute(plan["id"])
        new = ID3(p).getall("SYLT")[0]
        self.assertEqual((new.lang, new.desc, new.text), (old.lang, old.desc, old.text))
        self.assertEqual(lyrics.read(p)["synced"], "[00:01]New 日本語")

    def test_sidecar_stamp_and_changed_locks_block_writes(self):
        p = self.tone()
        music.scan(self.root)
        target = self.root / "existing.lrc"
        target.write_text("[00:00]old")
        specs = {str(p): [dict(name=target.name, text="[00:01]new", overwrite=True)]}
        plan = music.plan(
            dict(paths=[str(p)], changes={"title": ["New"]}, sidecars=specs)
        )
        original = music.filehash(p)
        stat = target.stat()
        os.utime(target, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
        with self.assertRaisesRegex(ValueError, "externally changed"):
            music.execute(plan["id"])
        self.assertEqual(music.filehash(p), original)
        image = self.image("source")
        plan = music.plan(
            dict(
                paths=[str(p)],
                changes={},
                sidecars={str(p): [dict(name="new.png", asset=image["asset"])]},
            )
        )
        music.settings({"locks": ["artwork"]})
        with self.assertRaisesRegex(ValueError, "locks changed"):
            music.execute(plan["id"])
        self.assertFalse((self.root / "new.png").exists())

        music.settings({"locks": []})
        old = music.plan(dict(paths=[str(p)], changes={"title": ["Legacy"]}))
        import json

        with music.db() as c:
            row = c.execute(
                "SELECT record FROM plans WHERE id=?", (old["id"],)
            ).fetchone()
            record = json.loads(row[0])
            record[0]["art"] = dict(data="", folder="folder.jpg")
            c.execute(
                "UPDATE plans SET record=? WHERE id=?", (json.dumps(record), old["id"])
            )
        with self.assertRaisesRegex(ValueError, "predates sidecar journalling"):
            music.execute(old["id"])
        self.assertEqual(music.filehash(p), original)
        self.assertFalse((self.root / "folder.jpg").exists())

    def test_provider_pacing_is_shared_between_processes(self):
        code = "import music_providers as p,time;exec('with p.provider_guard() as guard:\\n p.pace(guard)\\n print(time.monotonic(),flush=True)\\n p.finished(guard)')"
        env = dict(os.environ, PYTHONPATH=str(Path(music.__file__).parent))
        workers = [
            sp.Popen(
                [sys.executable, "-c", code],
                stdout=sp.PIPE,
                stderr=sp.PIPE,
                env=env,
                text=True,
            )
            for _ in range(2)
        ]
        times = []
        for worker in workers:
            out, err = worker.communicate(timeout=10)
            self.assertEqual(worker.returncode, 0, err)
            times.append(float(out))
        self.assertGreaterEqual(abs(times[1] - times[0]), 1.0)
