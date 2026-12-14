"""Library-wide operations on disposable files and a synthetic large index."""

import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib/dashboard"))
import music


class Library(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        env = patch.dict(os.environ, XDG_STATE_HOME=str(self.root / "state"))
        env.start()
        self.addCleanup(env.stop)

    def tone(self):
        p = self.root / "source.flac"
        sp.run(
            ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=d=0.04", p], check=True
        )
        return p

    def test_batch_and_album_across_pages(self):
        base = self.tone()
        folder = self.root / "Library_%" / "Artist" / "Album" / "Disc 1"
        folder.mkdir(parents=True)
        for i in range(205):
            p = folder / f"{i:03}.flac"
            shutil.copy2(base, p)
            music.save_tags(
                p,
                {
                    "title": ["Different" if i == 204 else "Wrong"],
                    "artist": ["Artist", "Guest"],
                    "albumartist": ["Artist"],
                    "album": ["Large album"],
                    "genre": ["Rock"],
                    "date": ["2026-01-01"],
                },
            )
        library = folder.parents[2]
        music.scan(library)
        query = dict(
            filters={
                "artist": "Guest",
                "genre": "Rock",
                "year": "2026",
                "folder": str(library),
            }
        )
        first = music.listing(query)
        self.assertEqual((first["total"], len(first["rows"])), (205, 200))
        self.assertEqual(len(music.listing(dict(query, offset=200))["rows"]), 5)
        self.assertEqual(music.listing(dict(filters={"artist": "Art"}))["total"], 0)
        selection = music.selection(dict(query=query))
        self.assertEqual(len(selection["paths"]), 205)
        self.assertIn("title", selection["mixed"])
        self.assertEqual(selection["tags"]["artist"], ["Artist", "Guest"])
        albums = music.albums(dict(search="204.flac"))
        self.assertEqual(albums["rows"][0]["count"], 205)
        album = music.selection(dict(query=dict(album=albums["rows"][0]["identity"])))
        self.assertEqual(len(album["paths"]), 205)
        self.assertEqual(
            music.facets(dict(field="path", parent=str(library)))["values"],
            [str(library / "Artist")],
        )
        self.assertEqual(
            music.facets(dict(field="path", parent=str(library / "Artist")))["values"],
            [str(library / "Artist/Album")],
        )
        plan = music.plan(
            dict(paths=selection["paths"], changes={"title": ["Correct"]})
        )
        self.assertEqual(len(plan["rows"]), 205)
        music.execute(plan["id"])
        for name in ("000.flac", "204.flac"):
            self.assertEqual(music.read(folder / name)[0]["title"], ["Correct"])
            self.assertEqual(music.audiohash(folder / name), music.audiohash(base))

    def test_incremental_rescan_does_not_read_unchanged_files(self):
        p = self.tone()
        music.scan(self.root)
        with (
            patch.object(music, "read", wraps=music.read) as read,
            patch.object(music, "audiohash", wraps=music.audiohash) as digest,
        ):
            self.assertIn("Indexed 0", music.scan(self.root)["message"])
            read.assert_not_called()
            digest.assert_not_called()
            music.save_tags(p, {"title": ["Changed"]})
            self.assertIn("Indexed 1", music.scan(self.root)["message"])
            self.assertEqual(read.call_count, 1)
            self.assertEqual(digest.call_count, 1)

    def test_large_selection_and_facet_paging(self):
        start = time.monotonic()
        with music.db() as c:
            c.executemany(
                "INSERT INTO tracks VALUES (?,?,?,?,?,?,?,?,?)",
                [
                    (
                        str(self.root / f"{i:05}.flac"),
                        str(self.root),
                        "stamp",
                        json.dumps(
                            dict(
                                title=[str(i)],
                                artist=[f"Artist {i // 40:03}"],
                                album=[f"Album {i // 300}"],
                                genre=["Rock"],
                                date=["2026"],
                            )
                        ),
                        100,
                        60,
                        0,
                        str(i),
                        "",
                    )
                    for i in range(12000)
                ],
            )
        result = music.selection(dict(query=dict(filters={"year": "2026"})))
        self.assertEqual(len(result["paths"]), 12000)
        self.assertIn("title", result["mixed"])
        self.assertEqual(music.facets(dict(field="artist"))["total"], 300)
        self.assertEqual(
            len(music.facets(dict(field="artist", offset=200))["values"]), 100
        )
        self.assertEqual(
            music.albums({})["total"], 320
        )  # artist boundaries split albums
        self.assertLess(time.monotonic() - start, 8)

    def test_release_id_groups_compilation_despite_inconsistent_tags(self):
        with music.db() as c:
            for i in range(2):
                c.execute(
                    "INSERT INTO tracks VALUES (?,?,?,?,?,?,?,?,?)",
                    (
                        str(self.root / f"{i}.flac"),
                        str(self.root),
                        "stamp",
                        json.dumps(
                            dict(
                                title=["Song"],
                                artist=[str(i)],
                                album=["Compilation"],
                                date=[str(2025 + i)],
                                musicbrainz_albumid=["same-release"],
                            )
                        ),
                        1,
                        1,
                        0,
                        str(i),
                        "",
                    ),
                )
        result = music.albums({})
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["rows"][0]["count"], 2)
