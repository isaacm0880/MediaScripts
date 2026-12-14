"""Synthetic native frames and raw-ID3/APEv2 preservation through real transactions."""

import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib/dashboard"))
import music
import music_art
import music_lyrics
import mutagen
from mutagen.id3 import USLT, SYLT, TXXX


class Compatibility(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.old = os.environ.get("XDG_STATE_HOME")
        os.environ["XDG_STATE_HOME"] = str(self.root / "state")
        self.addCleanup(self.restore_env)
        image = self.root / "front.png"
        sp.run(["magick", "-size", "50x40", "xc:blue", image], check=True)
        self.image = music_art.store(image.read_bytes())["asset"]

    def restore_env(self):
        if self.old is None:
            os.environ.pop("XDG_STATE_HOME", None)
        else:
            os.environ["XDG_STATE_HOME"] = self.old

    def audio(self, ext):
        path = self.root / ("song." + ext)
        sp.run(
            ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=d=0.04", path],
            check=True,
        )
        return path

    def test_raw_id3_and_apev2_multiple_art_and_exact_restore(self):
        for ext in ("wav", "aiff", "wv"):
            with self.subTest(ext=ext):
                path = self.audio(ext)
                music.save_tags(
                    path,
                    {
                        "title": ["Before"],
                        "artist": ["Artist"],
                        "lyrics": ["你好 🌍\nمرحبا"],
                        "unrelated": ["Keep"],
                    },
                )
                music_art.edit(
                    path,
                    {
                        "operations": [
                            {"op": "add", "asset": self.image, "type": 3},
                            {"op": "add", "asset": self.image, "type": 4},
                        ]
                    },
                )
                original = path.read_bytes()
                stream = music.audiohash(path)
                music.scan(self.root)
                preview = music.plan(
                    dict(
                        paths=[str(path)],
                        changes={"title": ["After"], "genre": ["Jazz"]},
                        art={
                            "operations": [
                                {
                                    "op": "move",
                                    "id": music_art.pictures(path)[1]["id"],
                                    "to": 0,
                                }
                            ]
                        },
                    )
                )
                result = music.execute(preview["id"])
                self.assertEqual(music.audiohash(path), stream)
                tags = music.read(path)[0]
                self.assertEqual(tags["title"], ["After"])
                self.assertEqual(tags["lyrics"], ["你好 🌍\nمرحبا"])
                self.assertEqual(tags["unrelated"], ["Keep"])
                images = music_art.pictures(path)
                self.assertEqual(len(images), 2)
                self.assertEqual([p["type"] for p in images], [4, 3])
                copy = self.root / ("type-check." + ext)
                copy.write_bytes(path.read_bytes())
                music_art.edit(
                    copy,
                    {"operations": [{"op": "type", "id": images[0]["id"], "type": 8}]},
                )
                self.assertEqual(music_art.pictures(copy)[0]["type"], 8)
                copy.unlink()
                music.undo(music.api(dict(action="history"))["rows"][0]["id"])
                self.assertEqual(path.read_bytes(), original)

    def test_native_language_word_timing_and_unchanged_frames(self):
        path = self.audio("mp3")
        raw = mutagen.File(path)
        raw.tags.add(
            USLT(encoding=3, lang="fra", desc="Translation", text="Bonjour 🌍")
        )
        raw.tags.add(USLT(encoding=3, lang="eng", desc="Original", text="Before"))
        raw.tags.add(
            SYLT(
                encoding=3,
                lang="fra",
                desc="Old",
                format=2,
                type=1,
                text=[("Bonjour", 100)],
            )
        )
        raw.tags.add(TXXX(encoding=3, desc="unrelated", text=["Keep"]))
        raw.save()
        original = path.read_bytes()
        stream = music.audiohash(path)
        music.scan(self.root)
        text = "[00:00.100]<00:00.100>你好 <00:00.200>世界\n[00:01.000]<00:01.000>مرحبا <00:01.500>🌍"
        preview = music.plan(
            dict(
                paths=[str(path)],
                changes={},
                nativeLyrics=dict(
                    plain=dict(
                        id="USLT:Original:eng",
                        language="eng",
                        description="Original",
                        text="Hello 🌍",
                    ),
                    synced=dict(language="eng", description="Words", text=text),
                ),
            )
        )
        result = music.execute(preview["id"])
        raw = mutagen.File(path)
        self.assertEqual(raw.tags["USLT:Translation:fra"].text, "Bonjour 🌍")
        self.assertEqual(raw.tags["USLT:Original:eng"].text, "Hello 🌍")
        self.assertEqual(raw.tags["SYLT:Old:fra"].text, [("Bonjour", 100)])
        words = raw.tags["SYLT:Words:eng"]
        self.assertEqual(words.text[1], ("世界\n", 200))
        self.assertEqual(music_lyrics.sylt_lrc(words), text)
        self.assertEqual(music.audiohash(path), stream)
        with self.assertRaisesRegex(ValueError, "select it explicitly"):
            music_lyrics.validate_native(
                path,
                {
                    "plain": dict(
                        language="fra", description="Translation", text="Overwrite"
                    )
                },
            )
        music.undo(music.api(dict(action="history"))["rows"][0]["id"])
        self.assertEqual(path.read_bytes(), original)

    def test_frame_based_sylt_readonly_and_invalid_native_times(self):
        path = self.audio("mp3")
        raw = mutagen.File(path)
        raw.tags.add(
            SYLT(
                encoding=3,
                lang="eng",
                desc="Frames",
                format=1,
                type=1,
                text=[("First", 50)],
            )
        )
        raw.save()
        data = music_lyrics.read(path)
        self.assertTrue(data["variants"]["synced"][0]["readOnly"])
        with self.assertRaisesRegex(ValueError, "read-only"):
            music_lyrics.validate_native(
                path, {"synced": dict(id="SYLT:Frames:eng", text="[00:01]First")}
            )
        with self.assertRaisesRegex(ValueError, "out of order"):
            music_lyrics.validate_native(
                path, {"synced": dict(text="[00:01]One\n[00:00.5]Two")}
            )

    def test_word_validation_rejects_negative_and_crossed_line_times(self):
        for text in ("[00:01]<-00:01>Bad", "[00:01]<00:03>Late\n[00:02]Next"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                music_lyrics.validate(text)
