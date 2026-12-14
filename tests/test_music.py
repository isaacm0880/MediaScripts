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
