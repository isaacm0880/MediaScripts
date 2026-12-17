"""Framecut suggestions must use the selected source frame without exporting."""
import base64
import importlib.util
import os
from pathlib import Path
import subprocess as sp
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('framecut_current_frame',ROOT/'lib/framecut/local-ui.py')
framecut=importlib.util.module_from_spec(spec)
spec.loader.exec_module(framecut)


class CurrentFrame(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.root=Path(cls.tmp.name)
        cls.clip=cls.root/'changing borders.mkv'
        sp.run(['ffmpeg','-v','error','-f','lavfi','-i',
                'color=white:s=280x160:r=10:d=1,pad=320:240:20:40:black',
                '-f','lavfi','-i','color=white:s=240x200:r=10:d=1,pad=320:240:40:20:black',
                '-filter_complex','[0:v][1:v]concat=n=2:v=1:a=0[v]',
                '-map','[v]','-c:v','ffv1',str(cls.clip)],check=True)
        cls.empty=cls.root/'black.mkv'
        sp.run(['ffmpeg','-v','error','-f','lavfi','-i','color=black:s=320x240:d=1',
                '-c:v','ffv1',str(cls.empty)],check=True)

    def call(self,time,path=None):
        with patch.dict(os.environ,{'XDG_CONFIG_HOME':str(self.root/'config')}):
            return framecut.process(dict(action='analyse_frame',path=str(path or self.clip),time=time))

    def test_selected_frame_changes_suggestion(self):
        before=self.clip.read_bytes()
        for time,crop in [(0.4,'280:160:20:40'),(1.4,'240:200:40:20')]:
            result=self.call(time)
            self.assertEqual(result['crop'],crop)
            self.assertEqual((result['w'],result['h']),(320,240))
            self.assertEqual(result['time'],time)
            self.assertTrue(base64.b64decode(result['src'].split(',')[1]).startswith(b'\xff\xd8'))
        self.assertEqual(before,self.clip.read_bytes())
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),['black.mkv','changing borders.mkv'])

    def test_invalid_or_unavailable_frames(self):
        for time in [-1,float('nan'),float('inf'),'bad',None,20]:
            with self.subTest(time=time),self.assertRaises(ValueError):
                self.call(time)
        with self.assertRaises(ValueError):
            self.call(0.4,self.empty)

    def test_shared_black_threshold(self):
        folder=self.root/'config/media-tools';folder.mkdir(parents=True,exist_ok=True)
        settings=folder/'video-remove-borders.conf'
        try:
            settings.write_text('LIMIT=0\n')
            self.assertEqual(self.call(.4)['crop'],'320:240:0:0')
            settings.write_text('LIMIT=invalid\n')
            with self.assertRaisesRegex(ValueError,'LIMIT'):
                self.call(.4)
        finally:settings.unlink()


if __name__=='__main__':unittest.main()
