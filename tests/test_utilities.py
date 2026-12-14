import sys
import subprocess as sp
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib/dashboard"))
import audio


class Utilities(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_audio(self):
        src = self.root / "two.mkv"
        sp.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "sine=d=1",
                "-f",
                "lavfi",
                "-i",
                "sine=f=880:d=1",
                "-map",
                "0",
                "-map",
                "1",
                "-metadata",
                "title=Test",
                "-c:a",
                "aac",
                str(src),
            ],
            check=True,
        )
        self.assertEqual(len(audio.tracks(src)["tracks"]), 2)
        data = dict(track=1, bitrate=128, channels=1, rate=48000, metadata=False)
        self.assertIn("audio/wav", audio.process(src, data)["src"])
        for fmt in [*audio.FORMATS, "copy"]:
            work = self.root / fmt
            work.mkdir()
            out = audio.process(src, dict(data, format=fmt), work)["output"]
            meta = audio.inspect(out)
            self.assertEqual(len(meta["streams"]), 1)
            self.assertNotIn("title", meta["format"].get("tags", {}))
            sp.run(["ffmpeg", "-v", "error", "-xerror", "-i", out, "-f", "null", "-"], check=True)

        def digest(path, track):
            return sp.check_output(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-i",
                    str(path),
                    "-map",
                    f"0:a:{track}",
                    "-c",
                    "copy",
                    "-f",
                    "hash",
                    "-",
                ]
            )

        self.assertEqual(digest(src, 1), digest(out, 0))

    def image(self):
        src = self.root / "sample.png"
        sp.run(["magick", "-size", "800x400", "plasma:fractal", str(src)], check=True)
        return src

    def test_resize(self):
        import images

        src = self.image()
        data = dict(format="jpg", width=400, height=400, lock=True, quality=95, limit=12)
        preview = images.preview("image", src, data)
        self.assertEqual(preview["dimensions"], "400x200")
        self.assertLessEqual(preview["size"], 12288)
        data.update(lock=False, limit=0)
        self.assertEqual(images.preview("image", src, data)["dimensions"], "400x400")

    def test_background(self):
        import images
        import system_info
        from unittest.mock import patch

        src = self.image()
        with patch.object(system_info, "model", return_value=None), self.assertRaises(ValueError):
            images.render("background", src, {}, self.root)
        if system_info.model() and not sp.call(
            [system_info.ai_python(), "-c", "import onnxruntime, PIL"], stderr=sp.DEVNULL
        ):
            out = images.render("background", src, {}, self.root)
            self.assertIn(
                b"a", sp.check_output(["magick", "identify", "-format", "%[channels]", out])
            )
