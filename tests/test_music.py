import os, sys, tempfile, unittest, subprocess as sp
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib/dashboard"))
import music


class Music(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.env = patch.dict(os.environ, {"XDG_STATE_HOME": str(self.root / "state")})
        self.env.start()
        self.addCleanup(self.env.stop)

    def make(self, ext):
        p = self.root / ("tone." + ext)
        sp.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "sine=d=0.2",
                "-metadata",
                "title=Incorrect",
                str(p),
            ],
            check=True,
        )
        return p

    def test_roundtrip(self):
        for ext in ("mp3", "flac", "m4a", "ogg", "opus"):
            with self.subTest(ext=ext):
                p = self.make(ext)
                before = music.filehash(p)
                digest = music.audiohash(p)
                music.scan(self.root)
                plan = music.plan(
                    dict(
                        paths=[str(p)],
                        changes={
                            "title": ["Correct"],
                            "artist": ["One", "Two"],
                            "lyrics": ["[00:00.00]Hello"],
                        },
                    )
                )
                music.execute(plan["id"])
                self.assertEqual(music.audiohash(p), digest)
                tags = music.read(p)[0]
                self.assertEqual(tags["title"], ["Correct"])
                self.assertIn("Hello", tags["lyrics"][0])
                row = music.api(dict(action="history"))["rows"][-1 if False else 0]
                music.undo(row["id"])
                self.assertEqual(music.filehash(p), before)

    def test_conflict_duplicate_mount(self):
        p = self.make("flac")
        q = self.root / "copy.flac"
        q.write_bytes(p.read_bytes())
        music.scan(self.root)
        self.assertEqual(music.listing(dict(flag="duplicates"))["total"], 2)
        with self.assertRaises(ValueError):
            music.plan(dict(paths=[str(p), str(q)], template="same", changes={}))
        plan = music.plan(dict(paths=[str(p)], changes={"title": ["New"]}))
        p.touch()
        with self.assertRaises(ValueError):
            music.execute(plan["id"])
        self.assertIn("Unavailable", music.scan(self.root / "missing")["message"])

    def test_bad_field_preserves_source(self):
        p = self.make("flac")
        before = music.filehash(p)
        music.scan(self.root)
        plan = music.plan(dict(paths=[str(p)], changes={"artist": ["new"]}))
        with patch.object(music, "save_tags", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                music.execute(plan["id"])
        self.assertEqual(music.filehash(p), before)

    def test_artwork(self):
        import music_art, base64

        image = self.root / "cover.jpg"
        sp.run(["magick", "-size", "40x40", "xc:red", image], check=True)
        for ext in ("mp3", "flac", "m4a", "ogg", "opus"):
            p = self.make(ext)
            music.scan(self.root)
            digest = music.audiohash(p)
            plan = music.plan(
                dict(
                    paths=[str(p)],
                    changes={},
                    art=dict(
                        data=base64.b64encode(image.read_bytes()).decode(), type=3
                    ),
                )
            )
            music.execute(plan["id"])
            self.assertEqual(len(music_art.pictures(p)), 1)
            self.assertEqual(music.audiohash(p), digest)

    def test_large_index(self):
        import time, json

        start = time.monotonic()
        with music.db() as c:
            c.executemany(
                "INSERT INTO tracks VALUES (?,?,?,?,?,?,?,?,?)",
                [
                    (
                        str(self.root / f"{i}.flac"),
                        str(self.root),
                        "test",
                        json.dumps(dict(artist=["Artist"], album=[str(i // 10)])),
                        100,
                        60,
                        0,
                        str(i),
                        "",
                    )
                    for i in range(12000)
                ],
            )
        result = music.listing(dict(sort="album", offset=11800))
        self.assertEqual(len(result["rows"]), 200)
        self.assertEqual(result["stats"]["files"], 12000)
        self.assertLess(time.monotonic() - start, 5)

    def test_provider_cache(self):
        import io, json
        import music_providers

        payload = dict(releases=[dict(id="release", title="Candidate", score=81)])
        with patch.object(
            music_providers,
            "urlopen",
            return_value=io.BytesIO(json.dumps(payload).encode()),
        ) as request:
            first = music_providers.api(
                dict(action="search", query="Synthetic", kind="release")
            )
            second = music_providers.api(
                dict(action="search", query="Synthetic", kind="release")
            )
            self.assertEqual(first, second)
            self.assertEqual(request.call_count, 1)

    def test_unknown_fields_and_rename(self):
        p = self.make("mp3")
        music.save_tags(p, {"PRIVATE": ["Keep me"]})
        music.scan(self.root)
        original = music.filehash(p)
        plan = music.plan(
            dict(
                paths=[str(p)],
                changes={
                    "title": ["Track"],
                    "artist": ["Name"],
                    "album": ["Album"],
                    "date": ["2026"],
                },
                template="{artist}/{album}/{title}",
            )
        )
        music.execute(plan["id"])
        dest = self.root / "Name/Album/Track.mp3"
        self.assertTrue(dest.exists())
        self.assertEqual(music.read(dest)[0]["PRIVATE"], ["Keep me"])
        row = music.api(dict(action="history"))["rows"][0]
        music.undo(row["id"])
        self.assertEqual(music.filehash(p), original)

    def test_recovery_after_replacement(self):
        p = self.make("flac")
        original = music.filehash(p)
        music.scan(self.root)
        plan = music.plan(dict(paths=[str(p)], changes={"title": ["New"]}))
        music.execute(plan["id"])
        r = music.api(dict(action="history"))["rows"][0]
        # Simulate interruption after filesystem replacement but before final journal status.
        import json

        data = {k: v for k, v in r.items() if k != "id"}
        data["status"] = "prepared"
        with music.db() as c:
            c.execute(
                "UPDATE transactions SET record=? WHERE id=?",
                (json.dumps(data), r["id"]),
            )
        music.undo(r["id"])
        self.assertEqual(music.filehash(p), original)
