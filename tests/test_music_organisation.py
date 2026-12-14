"""Organisation/recovery tests use only synthetic temporary files."""

import errno
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib/dashboard"))
import music
import music_organise as organise
import music_recovery as recovery
import music_storage as storage


class Organisation(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.library = self.root / "library"
        self.library.mkdir()
        env = patch.dict(os.environ, XDG_STATE_HOME=str(self.root / "state"))
        env.start()
        self.addCleanup(env.stop)

    def tone(self, name="one"):
        p = self.library / (name + ".flac")
        sp.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "sine=d=0.03",
                "-metadata",
                "title=Wrong",
                p,
            ],
            check=True,
        )
        return p

    def test_templates_batch_extraction_companions_and_undo(self):
        paths = [self.tone("01 - First"), self.tone("02 - Second")]
        for p in paths:
            p.with_suffix(".lrc").write_text("[00:00]日本語", encoding="utf8")
        original = {str(p): music.filehash(p) for p in paths}
        audio = music.audiohash(paths[0])
        music.scan(self.library)
        opts = dict(
            template="{album_artist:slug}/{album}[ ({year})]/{disc:02d}-{track:02d} - {title}",
            extract=r"(?P<tracknumber>\d+) - (?P<title>.+)",
            fallbacks={"album": ["literal:Unsorted"]},
        )
        plan = music.plan(dict(paths=list(original), organisation=opts, changes={}))
        self.assertTrue(
            all("/unknown-artist/Unsorted/01-0" in r["dest"] for r in plan["rows"])
        )
        music.execute(plan["id"])
        for index, row in enumerate(plan["rows"]):
            dest = Path(row["dest"])
            self.assertFalse(paths[index].exists())
            self.assertTrue(dest.with_suffix(".lrc").exists())
            self.assertEqual(
                music.read(dest)[0]["title"], [["First"], ["Second"]][index]
            )
            self.assertEqual(music.audiohash(dest), audio)
        for row in music.api(dict(action="history"))["rows"]:
            music.undo(row["id"])
        self.assertEqual({str(p): music.filehash(p) for p in paths}, original)
        self.assertTrue(all(p.with_suffix(".lrc").exists() for p in paths))
        empty = organise.empty_directories(dict(roots=[str(self.library)]))
        self.assertTrue(empty["rows"])
        before = len(empty["rows"])
        organise.empty_directories(
            dict(roots=[str(self.library)], directories=empty["rows"], confirm=True)
        )
        self.assertFalse((self.library / "unknown-artist").exists())
        self.assertTrue(self.library.exists())

    def test_collision_policies_and_named_presets(self):
        p, q = self.tone("one"), self.tone("two")
        music.scan(self.library)
        occupied = self.library / "same.flac"
        occupied.write_bytes(b"Keep me")
        with self.assertRaises(ValueError):
            music.plan(dict(paths=[str(p), str(q)], template="same", changes={}))
        skipped = music.plan(
            dict(
                paths=[str(p), str(q)],
                organisation=dict(template="same", conflict="skip"),
                changes={},
            )
        )
        self.assertEqual(len(skipped["skipped"]), 2)
        self.assertEqual(skipped["rows"], [])
        suffix = music.plan(
            dict(
                paths=[str(p), str(q)],
                organisation=dict(template="same", conflict="suffix"),
                changes={},
            )
        )
        self.assertEqual(
            [Path(r["dest"]).name for r in suffix["rows"]],
            ["same (2).flac", "same (3).flac"],
        )
        self.assertEqual(occupied.read_bytes(), b"Keep me")
        first = organise.preset(
            dict(
                operation="save",
                preset=dict(
                    name="Album",
                    template="{artist}/{title}",
                    regex=" +",
                    replacement="_",
                    fallbacks={"artist": ["literal:Unknown"]},
                ),
            )
        )["rows"][0]
        second = organise.preset(
            dict(operation="duplicate", id=first["id"], preset=dict(first, name="Copy"))
        )["rows"][1]
        self.assertNotEqual(first["id"], second["id"])
        edited = organise.preset(
            dict(
                operation="save",
                id=second["id"],
                preset=dict(second, template="{album}/{title}"),
            )
        )["rows"][1]
        self.assertEqual(edited["template"], "{album}/{title}")
        self.assertEqual(
            len(organise.preset(dict(operation="delete", id=first["id"]))["rows"]), 1
        )

    def test_unavailable_mount_and_disk_space(self):
        p = self.tone()
        music.scan(self.library)
        plan = music.plan(dict(paths=[str(p)], changes={"title": ["New"]}))
        moved = self.root / "disconnected"
        self.library.rename(moved)
        self.library.mkdir()
        with self.assertRaisesRegex(ValueError, "Storage changed"):
            music.execute(plan["id"])
        self.assertEqual(music.read(moved / p.name)[0]["title"], ["Wrong"])
        self.library.rmdir()
        moved.rename(self.library)
        with patch.object(
            storage.shutil,
            "disk_usage",
            return_value=shutil._ntuple_diskusage(100, 100, 0),
        ):
            with self.assertRaisesRegex(ValueError, "Insufficient disk"):
                music.execute(plan["id"])
        self.assertEqual(music.read(p)[0]["title"], ["Wrong"])
        self.assertEqual(music.api(dict(action="history"))["rows"], [])

    def partial_move(self):
        p = self.tone()
        music.scan(self.library)
        before = music.filehash(p)
        audio = music.audiohash(p)
        plan = music.plan(
            dict(paths=[str(p)], template="new/renamed", changes={"title": ["New"]})
        )
        dest = Path(plan["rows"][0]["dest"])
        real = storage.shutil.copyfileobj

        def interrupted(src, out, *args, **kw):
            if str(out.name) == str(dest):
                out.write(src.read(12))
                out.flush()
                os.fsync(out.fileno())
                raise OSError(errno.ENOSPC, "disk full")
            return real(src, out, *args, **kw)

        with (
            patch.object(
                storage.os, "link", side_effect=OSError(errno.EOPNOTSUPP, "unsupported")
            ),
            patch.object(storage.shutil, "copyfileobj", side_effect=interrupted),
            self.assertRaises(OSError),
        ):
            music.execute(plan["id"])
        record = music.api(dict(action="history"))["rows"][0]
        self.assertEqual(music.filehash(p), before)
        self.assertLess(dest.stat().st_size, p.stat().st_size)
        return p, dest, record, before, audio

    def test_partial_copy_resume_then_exact_restoration(self):
        p, dest, record, before, audio = self.partial_move()
        self.assertTrue(recovery.inspect({})["rows"][0]["canResume"])
        recovery.recover(dict(id=record["id"], mode="resume", confirm=True))
        self.assertFalse(p.exists())
        self.assertEqual(music.audiohash(dest), audio)
        self.assertEqual(music.read(dest)[0]["title"], ["New"])
        music.undo(record["id"])
        self.assertEqual(music.filehash(p), before)
        self.assertFalse(dest.exists())

    def test_partial_destination_external_changes_are_not_removed(self):
        p, dest, record, before, _ = self.partial_move()
        dest.write_bytes(b"External content")
        with self.assertRaises(ValueError):
            recovery.recover(dict(id=record["id"], mode="resume", confirm=True))
        with self.assertRaises(ValueError):
            music.undo(record["id"])
        self.assertEqual(dest.read_bytes(), b"External content")
        self.assertEqual(music.filehash(p), before)

    def test_real_cross_filesystem_copy_when_available(self):
        if not Path("/dev/shm").is_dir():
            self.skipTest("No second disposable filesystem")
        with tempfile.TemporaryDirectory(
            prefix="media-organise-", dir="/dev/shm"
        ) as location:
            target = Path(location)
            if target.stat().st_dev == self.library.stat().st_dev:
                self.skipTest("No separate filesystem")
            p = self.tone()
            before = music.filehash(p)
            music.scan(self.library)
            music.settings({"roots": [str(self.library), str(target)]})
            plan = music.plan(
                dict(
                    paths=[str(p)],
                    organisation=dict(template="Artist/Track", targetRoot=str(target)),
                    changes={"title": ["Moved"]},
                )
            )
            music.execute(plan["id"])
            dest = Path(plan["rows"][0]["dest"])
            self.assertTrue(dest.is_file())
            self.assertFalse(p.exists())
            music.undo(music.api(dict(action="history"))["rows"][0]["id"])
            self.assertEqual(music.filehash(p), before)
            self.assertFalse(dest.exists())

    def test_partial_sidecar_and_interrupted_restore_can_resume(self):
        p = self.tone()
        music.scan(self.library)
        before = music.filehash(p)
        plan = music.plan(
            dict(
                paths=[str(p)],
                changes={"title": ["New"]},
                sidecars={
                    str(p): [
                        dict(name="{stem}.lrc", text="[00:00]日本語", kind="lyrics")
                    ]
                },
            )
        )
        side = p.with_suffix(".lrc")
        real = storage.shutil.copyfileobj

        def interrupt(src, out, *args, **kwargs):
            if str(out.name) == str(side):
                out.write(src.read(4))
                out.flush()
                os.fsync(out.fileno())
                raise OSError(errno.ENOSPC, "Full during sidecar")
            return real(src, out, *args, **kwargs)

        with (
            patch.object(
                storage.os, "link", side_effect=OSError(errno.EOPNOTSUPP, "unsupported")
            ),
            patch.object(storage.shutil, "copyfileobj", side_effect=interrupt),
            self.assertRaises(OSError),
        ):
            music.execute(plan["id"])
        key = music.api(dict(action="history"))["rows"][0]["id"]
        self.assertEqual(side.read_bytes(), "[00:00]日本語".encode()[:4])
        recovery.recover(dict(id=key, mode="resume", confirm=True))
        self.assertEqual(side.read_text(), "[00:00]日本語")
        with (
            patch.object(
                storage,
                "restore_copy",
                side_effect=OSError(errno.ENOSPC, "Full during restore"),
            ),
            self.assertRaises(OSError),
        ):
            music.undo(key)
        self.assertEqual(recovery.load(key)["status"], "restoring")
        recovery.recover(dict(id=key, mode="restore", confirm=True))
        self.assertEqual(music.filehash(p), before)
        self.assertFalse(side.exists())

    def test_explicit_remount_revalidation_retains_known_data(self):
        p, dest, record, before, audio = self.partial_move()
        key = record["id"]
        known = recovery.load(key)
        known["sourceGuard"] = dict(known["sourceGuard"], inode=-1)
        known["destGuard"] = dict(known["destGuard"], inode=-1)
        recovery.save(key, known)
        with self.assertRaisesRegex(ValueError, "Storage changed"):
            recovery.recover(dict(id=key, mode="resume", confirm=True))
        with self.assertRaises(ValueError):
            recovery.recover(dict(id=key, mode="revalidate"))
        recovery.recover(dict(id=key, mode="revalidate", confirm=True))
        self.assertEqual(music.filehash(p), before)
        recovery.recover(dict(id=key, mode="resume", confirm=True))
        self.assertEqual(music.audiohash(dest), audio)
        music.undo(key)
        self.assertEqual(music.filehash(p), before)

    def test_partial_restoration_on_no_hardlink_storage_resumes_safely(self):
        p = self.tone()
        p.with_suffix(".lrc").write_text("[00:00]Original 日本語", encoding="utf8")
        before = music.filehash(p)
        music.scan(self.library)
        plan = music.plan(
            dict(paths=[str(p)], changes={"title": ["New"]}, template="moved/song")
        )
        music.execute(plan["id"])
        key = music.api(dict(action="history"))["rows"][0]["id"]
        real = storage.shutil.copyfileobj

        def fail(src, out, *args, **kwargs):
            if str(out.name) == str(p):
                out.write(src.read(15))
                out.flush()
                os.fsync(out.fileno())
                raise OSError(errno.ENOSPC, "Interrupted restore copy")
            return real(src, out, *args, **kwargs)

        with (
            patch.object(
                storage.os,
                "link",
                side_effect=OSError(errno.EOPNOTSUPP, "No hardlinks"),
            ),
            patch.object(storage.shutil, "copyfileobj", side_effect=fail),
            self.assertRaises(OSError),
        ):
            music.undo(key)
        self.assertEqual(p.stat().st_size, 15)
        journal = recovery.load(key)
        self.assertTrue(Path(journal["restoration"]["stage"]).is_file())
        self.assertTrue(Path(journal["dest"]).is_file())
        # Unknown changes to the partial original are preserved/refused.
        partial = p.read_bytes()
        p.write_bytes(b"External")
        with self.assertRaises(ValueError):
            recovery.recover(dict(id=key, mode="restore", confirm=True))
        p.write_bytes(partial)
        with patch.object(
            storage.os, "link", side_effect=OSError(errno.EOPNOTSUPP, "No hardlinks")
        ):
            recovery.recover(dict(id=key, mode="restore", confirm=True))
        self.assertEqual(music.filehash(p), before)
        self.assertEqual(p.with_suffix(".lrc").read_text(), "[00:00]Original 日本語")
        self.assertFalse(Path(journal["dest"]).exists())
        self.assertFalse(Path(journal["restoration"]["stage"]).exists())
