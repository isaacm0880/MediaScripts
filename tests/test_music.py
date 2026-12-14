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
                changes = {key: ["Test"] for key in music.FIELDS}
                changes.update(
                    title=["Correct"],
                    artist=["One", "Two"],
                    date=["2026-12-14"],
                    originaldate=["1999"],
                    tracknumber=["1/12"],
                    discnumber=["1/2"],
                    bpm=["120"],
                    lyrics=["[00:00.00]Hello"],
                    musicbrainz_trackid=["11111111-1111-1111-1111-111111111111"],
                )
                music.scan(self.root)
                plan = music.plan(
                    dict(
                        paths=[str(p)],
                        changes=changes,
                    )
                )
                music.execute(plan["id"])
                self.assertEqual(music.audiohash(p), digest)
                tags = music.read(p)[0]
                for key, value in changes.items():
                    self.assertEqual(tags[key], value, key)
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

    def test_explicit_extra_field_removal(self):
        for ext in ("mp3", "flac", "m4a", "ogg", "opus"):
            with self.subTest(ext=ext):
                p = self.make(ext)
                changes = {
                    "lyrics": ["[00:00.00]Hello"],
                    "comment": ["Remove this"],
                    "originaldate": ["1999"],
                    "PRIVATE": ["Remove this too"],
                }
                music.save_tags(p, {**changes, "composer": ["Preserve me"]})
                before = music.filehash(p)
                digest = music.audiohash(p)
                music.scan(self.root)
                plan = music.plan(
                    dict(paths=[str(p)], changes={k: [] for k in changes})
                )
                music.execute(plan["id"])
                tags = music.read(p)[0]
                self.assertFalse(
                    set(k.lower() for k in tags) & {k.lower() for k in changes}
                )
                self.assertEqual(tags["composer"], ["Preserve me"])
                self.assertEqual(music.audiohash(p), digest)
                row = music.api(dict(action="history"))["rows"][0]
                music.undo(row["id"])
                self.assertEqual(music.filehash(p), before)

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

    def test_portable_template_validation(self):
        p = self.make("flac")
        music.scan(self.root)
        for template in ("bad:name", "bad\\name", "bad?name", "CON", "../escape"):
            with self.subTest(template=template), self.assertRaises(ValueError):
                music.plan(dict(paths=[str(p)], changes={}, template=template))

    def test_restore_interrupted_move(self):
        import shutil

        p = self.make("flac")
        original = music.filehash(p)
        for state in ("original_intact", "destination_missing", "external_destination"):
            with self.subTest(state=state):
                music.scan(self.root)
                plan = music.plan(
                    dict(paths=[str(p)], changes={"title": ["New"]}, template="moved")
                )
                music.execute(plan["id"])
                row = music.api(dict(action="history"))["rows"][0]
                dest = Path(row["dest"])
                if state == "destination_missing":
                    dest.unlink()
                else:
                    shutil.copy2(row["backup"], p)
                if state == "external_destination":
                    dest.write_bytes(b"External changes")
                    with self.assertRaises(ValueError):
                        music.undo(row["id"])
                    self.assertEqual(dest.read_bytes(), b"External changes")
                    self.assertEqual(music.filehash(p), original)
                    continue
                music.undo(row["id"])
                self.assertFalse(dest.exists())
                self.assertEqual(music.filehash(p), original)
                self.assertEqual(
                    music.api(dict(action="history"))["rows"][0]["status"], "restored"
                )
