"""Resumable workflow control with mocked inference and real subtitle export."""
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path[:0]=[str(Path(__file__).resolve().parents[1]/'lib/dashboard'),str(Path(__file__).resolve().parents[1]/'lib')]
import ai_captions as captions
import ai_workflows as workflows
import video_common as media

class Workflows(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
        env=patch.dict(os.environ,XDG_STATE_HOME=str(self.root/'state'),XDG_CONFIG_HOME=str(self.root/'config'));env.start();self.addCleanup(env.stop)
        self.source=self.root/'source.wav';media.run(media.ffmpeg(['-f','lavfi','-i','sine=d=1',self.source]));self.calls=[]
    def worker_fixture(self,data,stage,report):
        self.calls.append(data['action'])
        if data['action']=='enhance':
            folder=stage/'fixture';folder.mkdir();shutil.copyfile(data['path'],folder/'fixture.wav');return dict(output=str(folder),files=['fixture.wav'])
        if data['action']=='transcribe':
            doc=captions.create(data['path'],[dict(text='Fixture 你好',start=.1,end=.8)]);return dict(output='',project=doc['id'])
        return captions.export(data,stage)
    def test_recovery_preserves_completed_steps_and_source(self):
        data=dict(path=str(self.source),task='a'*32,steps=[{'action':'enhance'},{'action':'transcribe'},{'action':'caption_export','format':'srt'}])
        first=self.root/'first';first.mkdir()
        with patch('ai_tools.process',self.worker_fixture):
            def stop(value):raise RuntimeError('fixture interruption')
            with self.assertRaisesRegex(RuntimeError,'fixture interruption'):workflows.run(data,first,stop)
            self.assertEqual(self.calls,['enhance'])
            second=self.root/'second';second.mkdir();result=workflows.run(data,second,lambda p:None)
        self.assertEqual(self.calls,['enhance','transcribe','caption_export'])
        self.assertIn('Fixture 你好',next(Path(result['output']).glob('*.srt')).read_text())
        self.assertEqual(captions.load(result['project'])['source']['path'],str(self.source))
    def test_reject_external_input_override(self):
        work=self.root/'work';work.mkdir()
        with self.assertRaisesRegex(ValueError,'external input'):workflows.run(dict(path=str(self.source),task='b'*32,steps=[{'action':'enhance','path':'/not-authorised'}]),work,lambda p:None)

if __name__=='__main__':unittest.main()
