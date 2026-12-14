"""Offline identification fixtures: permutations, editions, ambiguity and review."""

import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib/dashboard"))
import music
import music_match as match


def credits(name):
    return [{"name": name, "artist": {"id": "artist-" + name, "name": name}}]


def recording(title, artist, length, position, rid):
    return dict(
        title=title,
        position=position,
        length=length,
        recording=dict(id=rid, title=title, **{"artist-credit": credits(artist)}),
    )


def release():
    return dict(
        id="album-id",
        title="Compilation (Deluxe)",
        date="2026",
        **{"artist-credit": credits("Various Artists")},
        media=[
            dict(
                position=1,
                **{"track-count": 2},
                tracks=[
                    recording("Opening", "Alice", 100000, 1, "r1"),
                    recording("Shared", "Bob", 120000, 2, "r2"),
                ],
            ),
            dict(
                position=2,
                **{"track-count": 2},
                tracks=[
                    recording("Shared", "Carol", 140000, 1, "r3"),
                    recording("Bonus (Live)", "Dave", 180000, 2, "r4"),
                ],
            ),
        ],
    )


class Matching(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        env = patch.dict(os.environ, XDG_STATE_HOME=str(self.root / "state"))
        env.start()
        self.addCleanup(env.stop)

    def local(self, name, title, artist, duration, track=None, disc=None):
        tags = dict(title=[title], artist=[artist])
        if track is not None:
            tags["tracknumber"] = [str(track)]
        if disc is not None:
            tags["discnumber"] = [str(disc)]
        path = str(self.root / (name + ".flac"))
        with music.db() as c:
            c.execute(
                "INSERT INTO tracks VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    path,
                    str(self.root),
                    "fixture",
                    json.dumps(tags),
                    10,
                    duration,
                    0,
                    name,
                    "",
                ),
            )
        return path

    def test_global_assignment_and_rectangles(self):
        self.assertEqual(match.assignment([[90, 89], [88, 10]], 2), [1, 0])
        self.assertEqual(match.assignment([[90], [85], [10]], 1), [0, None, None])
        self.assertEqual(match.assignment([[80, 95, 90]], 3), [1])
        self.assertEqual(match.assignment([[10, 20]], 2), [None])
        self.assertEqual(match.assignment([[]], 0), [None])

    def test_shuffled_multidisc_compilation_missing_and_unmatched(self):
        paths = [
            self.local("z", "Shared", "Carol", 140, 1, 2),
            self.local("a", "Opening", "Alice", 100, 1, 1),
            self.local("extra", "Noise", "Nobody", 900, 90, 9),
        ]
        result = match.align(dict(paths=paths, release=release()))
        self.assertEqual([r["target"] for r in result["rows"]], [2, 0, None])
        self.assertEqual([t["index"] for t in result["missing"]], [1, 3])
        self.assertEqual(result["rows"][0]["proposed"]["artist"], ["Carol"])
        self.assertEqual(
            result["rows"][0]["proposed"]["albumartist"], ["Various Artists"]
        )
        self.assertEqual(result["rows"][0]["proposed"]["discnumber"], ["2/2"])
        self.assertEqual(result["rows"][0]["proposed"]["tracknumber"], ["1/2"])
        reasons = " ".join(result["rows"][0]["reasons"])
        for field in ("title", "artist", "duration", "track number", "disc number"):
            self.assertIn(field, reasons)
        self.assertEqual(result["confidence"], 50)
        reverse = match.align(dict(paths=list(reversed(paths)), release=release()))
        self.assertEqual(
            {r["path"]: r["target"] for r in result["rows"]},
            {r["path"]: r["target"] for r in reverse["rows"]},
        )
        self.assertEqual(music.api(dict(action="history"))["rows"], [])

    def test_ambiguity_reassignment_and_unmatch(self):
        p = self.local("one", "Same", "Alice", 100)
        q = self.local("two", "Same", "Alice", 100)
        r = dict(
            id="dup",
            title="Duplicate tracks",
            media=[
                dict(
                    position=1,
                    tracks=[
                        recording("Same", "Alice", 100000, 1, "a"),
                        recording("Same", "Alice", 100000, 2, "b"),
                    ],
                )
            ],
        )
        result = match.align(dict(paths=[p, q], release=r))
        self.assertTrue(all(row["status"] == "ambiguous" for row in result["rows"]))
        old = result["rows"][1]["target"]
        result = match.reassign(dict(id=result["id"], path=p, target=old))
        self.assertEqual(result["rows"][0]["target"], old)
        self.assertEqual(len({row["target"] for row in result["rows"]}), 2)
        self.assertTrue(all(row["manual"] for row in result["rows"]))
        result = match.reassign(dict(id=result["id"], path=p, target=None))
        self.assertEqual(result["rows"][0]["status"], "unmatched")
        self.assertEqual(len(result["missing"]), 1)
        with self.assertRaises(ValueError):
            match.reassign(dict(id=result["id"], path=p, target=999))
        with self.assertRaises(ValueError):
            match.plan(dict(id=result["id"], accepted={}))

    def test_fingerprint_disambiguates_and_failure_is_optional(self):
        p = self.local("one", "Same", "Alice", 100)
        r = dict(
            id="dup",
            title="Versions",
            media=[
                dict(
                    position=1,
                    tracks=[
                        recording("Same", "Alice", 100000, 1, "a"),
                        recording("Same", "Alice", 100000, 2, "b"),
                    ],
                )
            ],
        )
        response = dict(
            status="ok", results=[dict(score=0.99, recordings=[dict(id="b")])]
        )
        with patch("music_providers.api", return_value=response) as provider:
            result = match.align(dict(paths=[p], release=r, fingerprint=True))
            self.assertEqual(result["rows"][0]["target"], 1)
            self.assertIn("AcoustID", " ".join(result["rows"][0]["reasons"]))
            provider.assert_called_once()
        damaged = self.local("damaged", "Incorrect metadata", "Nobody", 100, 99, 9)
        with patch("music_providers.api", return_value=response):
            identified = match.align(dict(paths=[damaged], release=r, fingerprint=True))
            self.assertEqual(identified["rows"][0]["target"], 1)
        with patch(
            "music_providers.api", side_effect=ValueError("Provider unavailable")
        ):
            result = match.align(dict(paths=[p], release=r, fingerprint=True))
            self.assertEqual(result["rows"][0]["status"], "ambiguous")
            self.assertIn(p, result["fingerprint_errors"])

    def test_deluxe_version_and_sparse_evidence(self):
        p = self.local("one", "Opening", "Alice", 100, 1, 1)
        standard = release()
        deluxe = release()
        deluxe["media"][0]["tracks"][0]["title"] = "Opening (Live)"
        deluxe["media"][0]["tracks"][0]["length"] = 130000
        a = match.align(dict(paths=[p], release=standard))["rows"][0]
        b = match.align(dict(paths=[p], release=deluxe))["rows"][0]
        self.assertGreater(a["confidence"], b["confidence"])
        local = dict(tags={"tracknumber": ["1"]}, duration=0)
        score, reasons = match.evidence(local, match.release_tracks(standard)[0])
        self.assertLess(score, match.MIN_SCORE)
        self.assertIn("Limited evidence", " ".join(reasons))

    def test_review_per_file_locks_stale_index_and_audio_integrity(self):
        paths = []
        for name in ("one", "two"):
            p = self.root / (name + ".flac")
            sp.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    "sine=d=0.04",
                    "-metadata",
                    "title=Opening",
                    "-metadata",
                    "artist=Alice",
                    p,
                ],
                check=True,
            )
            paths.append(str(p))
        music.scan(self.root)
        before = [music.filehash(Path(p)) for p in paths]
        hashes = [music.audiohash(Path(p)) for p in paths]
        result = match.align(dict(paths=paths, release=release()))
        music.settings({"locks": ["artist"]})
        plan = match.plan(
            dict(
                id=result["id"],
                accepted={
                    paths[0]: {"title": ["First"], "artist": ["Blocked"]},
                    paths[1]: {"title": ["Second"]},
                },
            )
        )
        self.assertEqual([music.filehash(Path(p)) for p in paths], before)
        self.assertNotIn("artist", plan["rows"][0]["changes"])
        music.execute(plan["id"])
        for i, p in enumerate(paths):
            self.assertEqual(music.read(p)[0]["title"], [["First"], ["Second"]][i])
            self.assertEqual(music.read(p)[0]["artist"], ["Alice"])
            self.assertEqual(music.audiohash(Path(p)), hashes[i])
        music.scan(self.root)
        with self.assertRaisesRegex(ValueError, "changed since alignment"):
            match.plan(dict(id=result["id"], accepted={paths[0]: {"title": ["Stale"]}}))
