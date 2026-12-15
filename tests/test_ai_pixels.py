"""Real FFmpeg pipeline tests with explicitly mocked neural stages (NOT inference)."""
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path[:0]=[str(Path(__file__).resolve().parents[1]/'lib/dashboard'),str(Path(__file__).resolve().parents[1]/'lib')]
import ai_models as models
import ai_pixels as pixels
import video_common as media

class PixelPipeline(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
        env=patch.dict(os.environ,XDG_STATE_HOME=str(self.root/'state'),XDG_CONFIG_HOME=str(self.root/'config'));env.start();self.addCleanup(env.stop)
        self.source=self.root/'source.mp4'
        media.run(media.ffmpeg(['-f','lavfi','-i','testsrc2=s=160x90:r=12:d=2','-f','lavfi','-i','sine=d=2','-c:v','libx264','-c:a','aac',self.source]))
        models.settings({'segmentSeconds':1})
        p=patch('ai_pixels.models.require',return_value=self.root);p.start();self.addCleanup(p.stop)
    def test_upscale_segments_and_audio_copy(self):
        from PIL import Image
        def mocked_neural(source,target,key,options):
            with Image.open(source) as image:image.resize((320,180)).save(target)
        work=self.root/'work';work.mkdir()
        with patch('ai_pixels.upscale_image',mocked_neural):result=pixels.video(dict(action='upscale_video',path=str(self.source),model='realsr-photo',task='a'*32,scale=2),work,lambda p:None)
        output=Path(result['output'])/'processed.mkv';meta=media.probe(output);self.assertEqual((meta['video']['width'],meta['video']['height']),(320,180));media.decode(output,expected_frames=24)
        def audiohash(path):return sp.check_output(['ffmpeg','-v','error','-i',str(path),'-map','0:a:0','-c','copy','-f','hash','-'])
        self.assertEqual(audiohash(output),audiohash(self.source))
    def test_interpolation_counts_and_scene_gate(self):
        from PIL import Image
        calls=[]
        def mocked_neural(a,b,out,timestep,model):
            calls.append(timestep)
            with Image.open(a) as first,Image.open(b) as second:Image.blend(first,second,timestep).save(out)
        work=self.root/'work';work.mkdir()
        with patch('ai_pixels.interpolate_pair',mocked_neural):result=pixels.video(dict(action='interpolate',path=str(self.source),task='b'*32,fps=50),work,lambda p:None)
        output=Path(result['output'])/'processed.mkv';media.decode(output,expected_frames=100);self.assertTrue(calls)
        self.assertAlmostEqual(media.probe(output)['duration'],2,delta=.06)
        a=self.root/'black.png';b=self.root/'white.png';Image.new('RGB',(32,32),'black').save(a);Image.new('RGB',(32,32),'white').save(b);self.assertTrue(pixels.scene_change(a,b))

if __name__=='__main__':unittest.main()
