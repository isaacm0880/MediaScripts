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

    def test_join_and_region(self):
        other = self.root / "other.wav"
        sp.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "sine=f=880:r=48000:d=1",
                other,
            ],
            check=True,
        )
        clips = [dict(studio.source(self.src, 0), end=0.8), studio.source(other, 0)]
        chain = [
            dict(
                kind="Muffler",
                cutoff=180,
                strength=100,
                gain=-10,
                resonance=0.7,
                reverb=0,
            ),
            dict(kind="Echo", off=True),
        ]
        out = studio.render(
            dict(self.data, clips=clips, region=[0, 0.8], effects=chain), self.root
        )["output"]
        meta = audio.inspect(out)
        self.assertEqual(meta["streams"][0]["channels"], 2)
        self.assertEqual(meta["streams"][0]["sample_rate"], "44100")
        self.assertAlmostEqual(float(meta["format"]["duration"]), 1.8, places=2)
        samples = array.array(
            "h",
            sp.check_output(
                ["ffmpeg", "-v", "error", "-i", out, "-ac", "1", "-f", "s16le", "-"]
            ),
        )
        self.assertLess(max(samples[:30000]) * 5, max(samples[-30000:]))

    def test_chain(self):
        chain = [
            dict(kind="High pass", cutoff=200),
            dict(kind="Equaliser", bass=8, mid=0, treble=1),
            dict(
                kind="Muffler",
                cutoff=3500,
                strength=75,
                gain=-2,
                resonance=0.7,
                reverb=30,
            ),
            dict(kind="Echo", delay=200, decay=40),
            dict(kind="Normalise", LUFS=-16),
        ]
        out = studio.render(dict(self.data, effects=chain), self.root)["output"]
        self.assertGreater(float(audio.inspect(out)["format"]["duration"]), 3.1)

    def test_tags_and_cover(self):
        src = self.root / "tagged.mp3"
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
                "color=c=red:s=100x100:d=0.1",
                "-map",
                "0:a",
                "-map",
                "1:v",
                "-frames:v",
                "1",
                "-c:v",
                "mjpeg",
                "-disposition:v",
                "attached_pic",
                "-metadata",
                "title=Test",
                src,
            ],
            check=True,
        )
        out = studio.render(dict(self.data, path=str(src), format="mp3"), self.root)[
            "output"
        ]
        meta = audio.inspect(out)
        self.assertEqual(meta["format"]["tags"]["title"], "Test")
        art = sp.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v",
                "-show_entries",
                "stream_disposition=attached_pic",
                "-of",
                "csv=p=0",
                out,
            ]
        )
        self.assertEqual(art.strip(), b"1")
