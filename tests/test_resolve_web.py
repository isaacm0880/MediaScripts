import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'lib/frameconvert'))
from resolve_options import build


class ResolveOptions(unittest.TestCase):
    def plan(self, **kwargs):
        options = dict(container='mov', video='copy', audio='pcm_s16le', track='all')
        return build('clip.mp4', {'tracks': ['English', 'French']}, options | kwargs)

    def test_audio_only(self):
        ext, args, count = self.plan()
        self.assertEqual((ext, count), ('mov', 2))
        self.assertEqual(args[args.index('-c:v') + 1], 'copy')
        self.assertIn('pcm_s16le', args)
        self.assertIn('48000', args)

    def test_keep_audio_ignores_mix_and_rate(self):
        _, args, count = self.plan(video='dnxhr_hqx', audio='copy', track='1', stereo=True)
        self.assertEqual(count, 1)
        self.assertIn('0:a:1', args)
        self.assertNotIn('-ac', args)
        self.assertNotIn('-ar', args)
        self.assertIn('yuv422p10le', args)

    def test_silent(self):
        _, args, count = self.plan(audio='none')
        self.assertEqual(count, 0)
        self.assertIn('-an', args)

    def test_incompatible_options(self):
        for options in [dict(container='mp4'), dict(audio='flac'), dict(track='2'), dict(subs=True)]:
            with self.assertRaises(ValueError):
                self.plan(**options)

    def test_subtitles_and_cfr(self):
        _, args, _ = self.plan(container='mkv', video='dnxhr_sq', fps='25', subs=True)
        self.assertIn('0:s?', args)
        self.assertIn('cfr', args)
