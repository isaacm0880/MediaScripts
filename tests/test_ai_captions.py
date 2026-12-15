"""Transcript editing/export tests; no transcription inference is mocked as real."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path[:0]=[str(Path(__file__).resolve().parents[1]/'lib/dashboard'),str(Path(__file__).resolve().parents[1]/'lib')]
import ai_captions as c

class Captions(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
        env=patch.dict(os.environ,XDG_STATE_HOME=str(self.root/'state'),XDG_CONFIG_HOME=str(self.root/'config'));env.start();self.addCleanup(env.stop)
        self.source=self.root/'source.mp4'
        sp.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=s=160x90:r=12:d=2','-f','lavfi','-i','sine=d=2','-c:v','libx264','-c:a','aac',str(self.source)],check=True)
        self.doc=c.create(self.source,[dict(text='你好',start=.1,end=.4),dict(text='café!',start=.5,end=1)])
    def test_unicode_roundtrips_edits_offsets_and_exports(self):
        for fmt in ('srt','vtt','ass','lrc','txt','json'):
            value=c.render(self.doc,fmt,{});self.assertIn('你好',value);self.assertIn('café',value)
        changed=c.edit(dict(id=self.doc['id'],revision=0,offset=.2));self.assertAlmostEqual(changed['words'][0]['start'],.3)
        undo=c.edit(dict(id=self.doc['id'],revision=1,operation='undo'));self.assertEqual(undo['words'],self.doc['words'])
        redo=c.edit(dict(id=self.doc['id'],revision=2,operation='redo'));self.assertEqual(redo['words'],changed['words'])
        with self.assertRaises(ValueError):c.edit(dict(id=self.doc['id'],revision=3,offset=-5))
        with self.assertRaises(ValueError):c.edit(dict(id=self.doc['id'],revision=0,offset=1))
        self.assertIn('****',c.render(self.doc,'srt',dict(profanity=True,profanityWords=['café'])))
    def test_embed_and_burn_in_real_ffmpeg(self):
        for mode in ('embed','burn'):
            work=self.root/mode;work.mkdir();result=c.export(dict(id=self.doc['id'],format='srt',video=mode),work);out=Path(result['output'])/'captioned.mkv'
            data=json.loads(sp.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(out)]));self.assertEqual(any(s['codec_type']=='subtitle' for s in data['streams']),mode=='embed')
    def test_whisper_token_fixture_not_inference(self):
        fixture={'transcription':[{'tokens':[{'id':2,'text':' Hello','offsets':{'from':0,'to':300}},{'id':3,'text':' world','offsets':{'from':300,'to':600}},{'id':4,'text':'!','offsets':{'from':600,'to':600}}]},{'tokens':[{'id':1,'text':'Next','offsets':{'from':700,'to':1000}}]}]}
        words,precise=c.parse(fixture);self.assertTrue(precise);self.assertEqual([w['text'] for w in words],['Hello','world!','Next'])
        with self.assertRaises(ValueError):c.validate([dict(text='bad',start=2,end=1)])

if __name__=='__main__':unittest.main()
