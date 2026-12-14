"""Persistent drafts, portable settings and referenced-asset expiry."""

import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib/dashboard"))
import music
import music_state as state
import music_art


class State(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.old = os.environ.get("XDG_STATE_HOME")
        os.environ["XDG_STATE_HOME"] = str(self.root / "state")
        self.addCleanup(self.restore)
        self.path = self.root / "tone.flac"
        sp.run(
            ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=d=0.02", self.path],
            check=True,
        )
        music.scan(self.root)

    def restore(self):
        if self.old is None:
            os.environ.pop("XDG_STATE_HOME", None)
        else:
            os.environ["XDG_STATE_HOME"] = self.old

    def test_preferences_export_import_never_exports_credentials(self):
        music.settings(
            dict(
                providerPriorities=[
                    "commons",
                    "coverartarchive",
                    "musicbrainz",
                    "lrclib",
                    "acoustid",
                ],
                countries=["GB"],
                languages=["eng"],
                artworkDefaults=dict(width=1000, format="png", quality=None),
            )
        )
        with music.db() as c:
            c.execute(
                "INSERT OR REPLACE INTO settings VALUES (?,?)",
                ("apiKey", json.dumps("PRIVATE")),
            )
        package = state.api(dict(action="settings_export"))
        self.assertNotIn("PRIVATE", json.dumps(package))
        self.assertNotIn("apiKey", music.api(dict(action="settings")))
        self.assertEqual(package["settings"]["languages"], ["eng"])
        with self.assertRaises(ValueError):
            state.api(
                dict(
                    action="settings_import",
                    package=dict(
                        package, settings=dict(package["settings"], token="SECRET")
                    ),
                    confirm=True,
                )
            )
        music.settings({"countries": ["US"]})
        state.api(dict(action="settings_import", package=package))
        self.assertEqual(music.settings()["countries"], ["US"])
        state.api(dict(action="settings_import", package=package, confirm=True))
        self.assertEqual(music.settings()["countries"], ["GB"])
        self.assertEqual(music.settings()["providerPriorities"][0], "commons")

    def test_draft_history_restart_and_stale_rebase(self):
        first = dict(paths=[str(self.path)], draft={"title": "First"})
        second = dict(first, draft={"title": "Second"})
        state.draft(dict(action="draft_save", key="metadata", value=first))
        doc = state.draft(dict(action="draft_save", key="metadata", value=second))
        self.assertEqual(state.load("metadata")["value"], second)
        self.assertEqual(
            state.draft(dict(action="draft_undo", key="metadata"))["value"], first
        )
        self.assertEqual(
            state.draft(dict(action="draft_redo", key="metadata"))["value"], second
        )
        music.save_tags(self.path, {"title": ["External"]})
        music.scan(self.root)
        with self.assertRaisesRegex(ValueError, "sources changed"):
            state.validate_draft("metadata")
        with self.assertRaises(ValueError):
            state.draft(dict(action="draft_rebase", key="metadata"))
        state.draft(dict(action="draft_rebase", key="metadata", confirm=True))
        self.assertEqual(state.validate_draft("metadata")["stale"], [])

    def test_draft_assets_and_unfinished_journals_are_pinned(self):
        image = self.root / "cover.png"
        sp.run(["magick", "-size", "40x40", "xc:red", image], check=True)
        keep = music_art.store(image.read_bytes())["asset"]
        sp.run(["magick", "-size", "40x40", "xc:blue", image], check=True)
        expire = music_art.store(image.read_bytes())["asset"]
        assets = music.home() / "art-assets"
        old = time.time() - 20 * 86400
        for path in assets.iterdir():
            os.utime(path, (old, old))
        state.draft(
            dict(
                action="draft_save",
                key="enrichment",
                value={
                    "items": [{"art": {"operations": [{"op": "add", "asset": keep}]}}]
                },
            )
        )
        state.maintenance()
        self.assertTrue((assets / keep).exists())
        self.assertFalse((assets / expire).exists())
        state.draft(dict(action="draft_delete", key="enrichment"))
        with music.db() as c:
            c.execute(
                "INSERT INTO transactions VALUES (?,?)",
                ("journal", json.dumps(dict(status="prepared", asset=keep))),
            )
        state.maintenance()
        self.assertTrue((assets / keep).exists())
        with music.db() as c:
            c.execute("DELETE FROM transactions")
        state.maintenance()
        self.assertFalse((assets / keep).exists())

    def test_active_plans_are_pinned_but_unused_previews_expire(self):
        image = self.root / "cover.png"
        sp.run(["magick", "-size", "40x40", "xc:red", image], check=True)
        asset = music_art.store(image.read_bytes())["asset"]
        plan = music.plan(
            dict(
                paths=[str(self.path)],
                changes={},
                art=dict(operations=[dict(op="add", asset=asset, type=3)]),
            )
        )
        old = time.time() - 20 * 86400
        path = music.home() / "art-assets" / asset
        os.utime(path, (old, old))
        with music.db() as c:
            c.execute("UPDATE object_times SET created=? WHERE kind='plan'", (old,))
        state.maintenance([plan["id"]])
        self.assertTrue(path.exists())
        with music.db() as c:
            c.execute("UPDATE object_times SET created=? WHERE kind='plan'", (old,))
        state.maintenance()
        self.assertFalse(path.exists())

    def test_own_write_advances_draft_without_losing_history(self):
        first = dict(paths=[str(self.path)], draft={"title": "First"})
        state.draft(dict(action="draft_save", key="metadata", value=first))
        second = dict(first, draft={"title": "Second"})
        doc = state.draft(dict(action="draft_save", key="metadata", value=second))
        plan = music.plan(
            dict(
                paths=[str(self.path)],
                changes={"title": ["Second"]},
                draftKey="metadata",
                draftRevision=doc["revision"],
            )
        )
        music.execute(plan["id"])
        self.assertEqual(state.validate_draft("metadata")["stale"], [])
        self.assertEqual(state.load("metadata")["history"][0], first)
        music.undo(music.api(dict(action="history"))["rows"][0]["id"])
        self.assertEqual(state.validate_draft("metadata")["stale"], [])

    def test_scan_excludes_working_files(self):
        import shutil

        hidden = self.root / ".media-tools-temporary-one.flac"
        shutil.copy2(self.path, hidden)
        music.scan(self.root)
        self.assertEqual(music.listing({})["total"], 1)
