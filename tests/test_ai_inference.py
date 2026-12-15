"""Opt-in REAL CPU inference using explicitly prepared isolated models and public speech.

No downloads occur here. Set MEDIA_TEST_AI_INFERENCE=1 and provide the registered
model state/runtime roots and permitted speech path documented in docs/local-ai.md.
"""
import json
import os
from pathlib import Path
import resource
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path[:0]=[str(Path(__file__).resolve().parents[1]/'lib/dashboard'),str(Path(__file__).resolve().parents[1]/'lib')]
import ai_models as models
import ai_tools
import ai_captions
import ai_audio
import ai_pixels
import video_common as media

@unittest.skipUnless(os.getenv('MEDIA_TEST_AI_INFERENCE')=='1','Opt-in real local AI models/permitted speech; no automatic downloads')
class RealCPU(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
        source=Path(os.environ['MEDIA_TEST_AI_STATE']);runtime=os.environ['MEDIA_TEST_AI_RUNTIME_HOME'];speech=Path(os.environ['MEDIA_TEST_AI_SPEECH'])
        old=resource.getrlimit(resource.RLIMIT_AS);self.addCleanup(lambda:resource.setrlimit(resource.RLIMIT_AS,old))
        env=patch.dict(os.environ,XDG_STATE_HOME=str(self.root/'state'),XDG_CONFIG_HOME=str(self.root/'config'),XDG_DATA_HOME=runtime,VK_DRIVER_FILES=str(self.root/'no-gpu-driver.json'));env.start();self.addCleanup(env.stop)
        records=json.loads((source/'registry.json').read_text())
        for row in records.values():row['owned']=False
        models.save(models.home()/'registry.json',records);models.settings({'backend':'cpu','threads':2,'tile':32,'segmentSeconds':1})
        self.speech=self.root/'speech.wav';media.run(media.ffmpeg(['-i',speech,'-t','3','-c:a','pcm_s16le',self.speech]))
    def work(self,name):
        path=self.root/name;path.mkdir();return path
    def test_actual_cached_whisper_language_and_word_timestamps(self):
        for key in ('whisper-onnx-tiny','whisper-ct2-large'):
            result=ai_captions.transcribe(dict(path=str(self.speech),model=key,language='auto'),self.work(key),lambda p:None);doc=ai_captions.load(result['project'])
            self.assertEqual(doc['language'],'en');self.assertIn('americans',' '.join(w['text'] for w in doc['words']).lower())
            if key=='whisper-ct2-large':self.assertGreaterEqual(len(doc['words']),4);self.assertEqual(doc['wordTiming'],'token estimates')
    def test_actual_demucs_and_rnnoise(self):
        for name,run in [('rnnoise',ai_audio.enhance),('demucs',ai_audio.separate)]:
            result=run(dict(path=str(self.speech),strength=.7),self.work(name),lambda p:None)
            if name=='demucs':self.assertEqual(set(result['files']),{'vocals.wav','drums.wav','bass.wav','other.wav','instrumental.wav'})
            for filename in result['files']:
                import subprocess
                data=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_format','-of','json',str(Path(result['output'])/filename)]));self.assertAlmostEqual(float(data['format']['duration']),3,delta=.03)
    def test_actual_esrgan_alpha_and_rife_cpu(self):
        from PIL import Image,ImageDraw,ImageChops
        source=self.root/'input.png';out=self.root/'out.png';image=Image.new('RGBA',(32,24),(255,255,255,0));ImageDraw.Draw(image).rectangle((4,4,26,20),fill=(0,128,255,180));image.save(source)
        ai_pixels.upscale_image(source,out,'esrgan-anime-official',{'scale':2})
        with Image.open(out) as result:self.assertEqual(result.size,(64,48));self.assertEqual(result.getchannel('A').getpixel((0,0)),0)
        a=self.root/'a.png';b=self.root/'b.png';middle=self.root/'middle.png'
        for path,x in [(a,8),(b,16)]:
            image=Image.new('RGB',(64,64),'white');ImageDraw.Draw(image).rectangle((x,16,x+16,40),fill='blue');image.save(path)
        ai_pixels.interpolate_pair(a,b,middle,.5,models.require('rife-v4.6'))
        with Image.open(a) as original,Image.open(middle) as result:self.assertEqual(result.size,(64,64));self.assertIsNotNone(ImageChops.difference(original,result).getbbox())
    def test_actual_visual_workflow(self):
        source=self.root/'source.mp4';media.run(media.ffmpeg(['-f','lavfi','-i','testsrc2=s=64x48:r=4:d=0.5','-f','lavfi','-i','sine=d=0.5','-c:v','libx264','-c:a','aac',source]))
        steps=[dict(action='upscale_video',model='esrgan-anime-official',scale=2),dict(action='interpolate',factor=2),dict(action='resolve')]
        result=ai_tools.process(dict(action='workflow',path=str(source),task='a'*32,steps=steps),self.work('visual'),lambda p:None)
        output=next(Path(result['output']).glob('*.mov'));data=media.probe(output);self.assertEqual(data['video']['width'],128);self.assertEqual(next(s['codec_name'] for s in data['streams'] if s['codec_type']=='audio'),'pcm_s16le');media.decode(output,expected_frames=4)
    def test_actual_dialogue_workflow(self):
        steps=[dict(action='separate',sourceStem='vocals'),dict(action='transcribe',model='whisper-ct2-large',language='auto'),dict(action='caption_export',format='srt')]
        result=ai_tools.process(dict(action='workflow',path=str(self.speech),task='b'*32,steps=steps),self.work('dialogue'),lambda p:None)
        text=next(Path(result['output']).glob('*.srt')).read_text();self.assertIn('-->',text);self.assertIn('fellow',text.lower())

if __name__=='__main__':unittest.main()
