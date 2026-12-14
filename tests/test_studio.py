import sys, unittest, tempfile, subprocess as sp, array
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib/dashboard"))
import studio, audio


class Studio(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root / "tone.mkv"
        sp.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=s=160x120:d=3",
                "-f",
                "lavfi",
                "-i",
                "sine=f=440:d=3:r=44100",
                "-af",
                "volume=0:enable='between(t,1,2)'",
                "-ac",
                "2",
                "-c:a",
                "flac",
                "-c:v",
                "libx264",
                str(self.src),
            ],
            check=True,
        )
        self.data = dict(path=str(self.src), track=0, format="flac")

    def test_silence(self):
        r = studio.api(dict(self.data, action="preview"))
        self.addCleanup(studio.media(r["token"]).unlink)
        ranges = studio.api(
            dict(
                action="detect",
                token=r["token"],
                threshold=-50,
                minimum=0.4,
                padding=0.1,
            )
        )["ranges"]
        self.assertEqual(len(ranges), 1)
        self.assertAlmostEqual(r["duration"], 3, places=1)
        out = studio.render(
            dict(self.data, cuts=ranges, fadeOut=0.1, fadeIn=0.1), self.root
        )["output"]
        self.assertAlmostEqual(
            float(audio.inspect(out)["format"]["duration"]), 2.2, delta=0.05
        )

    def test_video(self):
        out = studio.render(
            dict(
                self.data, format="video", effects=[dict(kind="Denoise", reduction=9)]
            ),
            self.root,
        )["output"]

        def digest(p):
            return sp.check_output(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-i",
                    p,
                    "-map",
                    "0:v",
                    "-c",
                    "copy",
                    "-f",
                    "hash",
                    "-",
                ]
            )

        self.assertEqual(digest(out), digest(self.src))

    def test_pitch(self):
        d = dict(self.data, effects=[dict(kind="Speed & pitch", speed=1, pitch=12)])
        out = studio.render(d, self.root)["output"]
        samples = array.array(
            "h",
            sp.check_output(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-i",
                    out,
                    "-ss",
                    "0.2",
                    "-t",
                    "0.5",
                    "-ac",
                    "1",
                    "-f",
                    "s16le",
                    "-",
                ]
            ),
        )
        self.assertAlmostEqual(
            sum(x < 0 <= y for x, y in zip(samples, samples[1:])) * 2, 880, delta=12
        )
