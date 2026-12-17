"""Reuse completed encodes after publication failure and destination changes."""
import errno
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'lib/dashboard'))
import jobs


class SavedExports(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.output=self.root/'output';self.output.mkdir()
        self.other=self.root/'other';self.other.mkdir()
        self.source=self.root/'source.mp4'
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=s=160x90:d=0.3',
                        '-c:v','libx264',str(self.source)],check=True)
        self.data=dict(action='convert',path=str(self.source),profile='mp4',quality='normal',track='all',choose=False)
        self.queue=jobs.Jobs(self.root/'state');self.addCleanup(lambda:self.queue.close())

    def wait(self,key,state):
        for _ in range(300):
            result=self.queue.get(key)
            if result['status']==state:return result
            time.sleep(.02)
        self.fail(result)

    def failed_encode(self,tool='convert'):
        with patch('jobs.publish',side_effect=PermissionError(errno.EACCES,'destination denied')):
            key=self.queue.submit(tool,self.data,self.output)['job']
            record=self.wait(key,'failed')
        self.assertIn('Encoding finished',record['error'])
        receipt=record['prepared'];path=Path(receipt['output'])
        self.assertTrue(path.is_file())
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),receipt['sha256'])
        return key,path,path.read_bytes()

    def test_destination_change_reuses_encode_without_worker(self):
        original=self.source.read_bytes();key,path,encoded=self.failed_encode()
        with patch('jobs.subprocess.Popen',side_effect=AssertionError('Encoder must not restart')):
            response=self.queue.submit('convert',dict(self.data,choose=True),self.other)
            self.assertEqual(response,dict(job=key,reused=True))
            record=self.wait(key,'completed')
        self.assertEqual(Path(record['result']['output']).read_bytes(),encoded)
        self.assertFalse(path.exists());self.assertEqual(self.source.read_bytes(),original)

    def test_crop_destination_change_ignores_preview_position(self):
        self.data=dict(action='export',path=str(self.source),encoder='x264',quality=18,
                       container='mkv',crop='160:80:0:0',choose=False,time=.1)
        key,path,encoded=self.failed_encode('crop')
        with patch('jobs.subprocess.Popen',side_effect=AssertionError('Encoder must not restart')):
            response=self.queue.submit('crop',dict(self.data,time=.2),self.other)
            self.assertEqual(response,dict(job=key,reused=True))
            record=self.wait(key,'completed')
        self.assertEqual(Path(record['result']['output']).read_bytes(),encoded)

    def test_restart_clear_and_retry_save(self):
        key,path,encoded=self.failed_encode()
        self.queue.close();self.queue=jobs.Jobs(self.root/'state')
        self.queue.action(dict(action='clear'))
        self.assertTrue(path.is_file());self.assertTrue(self.queue.get(key)['prepared'])
        with patch('jobs.subprocess.Popen',side_effect=AssertionError('Encoder must not restart')):
            self.queue.action(dict(action='retry_save',id=key,folder=str(self.other)))
            record=self.wait(key,'completed')
        self.assertEqual(Path(record['result']['output']).read_bytes(),encoded)

    def test_modified_encode_refused_and_explicit_discard(self):
        key,path,encoded=self.failed_encode()
        path.write_bytes(bytes([encoded[0]^1])+encoded[1:])
        self.queue.action(dict(action='retry_save',id=key,folder=str(self.other)))
        record=self.wait(key,'failed')
        self.assertIn('changed',record['error']);self.assertTrue(record['prepared'])
        self.assertFalse(list(self.other.iterdir()))
        self.queue.action(dict(action='discard_prepared',id=key))
        self.assertFalse(path.exists());self.assertIsNone(self.queue.get(key)['prepared'])
        self.assertTrue(self.source.is_file())

    def test_changed_source_starts_new_encode(self):
        key,path,_=self.failed_encode()
        stat=self.source.stat();os.utime(self.source,ns=(stat.st_atime_ns,stat.st_mtime_ns+1000000))
        new=self.queue.submit('convert',self.data,self.other)['job']
        self.assertNotEqual(new,key)
        self.wait(new,'completed');self.assertTrue(path.is_file())

    def test_changed_options_start_new_encode(self):
        key,path,_=self.failed_encode()
        new=self.queue.submit('convert',dict(self.data,quality='small'),self.other)['job']
        self.assertNotEqual(new,key)
        self.wait(new,'completed');self.assertTrue(path.is_file())

    def test_cancelled_save_keeps_encode_for_retry(self):
        key,path,encoded=self.failed_encode()
        with self.queue.lock:
            self.queue.action(dict(action='retry_save',id=key,folder=str(self.other)))
            self.queue.action(dict(action='cancel',id=key))
        self.wait(key,'cancelled');self.assertTrue(path.is_file())
        self.queue.close();self.queue=jobs.Jobs(self.root/'state')
        with patch('jobs.subprocess.Popen',side_effect=AssertionError('Encoder must not restart')):
            self.queue.action(dict(action='retry_save',id=key,folder=str(self.other)))
            record=self.wait(key,'completed')
        self.assertEqual(Path(record['result']['output']).read_bytes(),encoded)

    def test_metadata_callback_failure_keeps_saved_output(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        key,path,encoded=self.failed_encode()
        record=self.queue.get(key);self.queue.save(record,tool='ai')
        hook=SimpleNamespace(published=Mock(side_effect=ValueError('source metadata unavailable')))
        with patch.dict(sys.modules,{'ai_tools':hook}):
            self.queue.action(dict(action='retry_save',id=key,folder=str(self.other)))
            record=self.wait(key,'completed')
            for _ in range(100):
                record=self.queue.get(key)
                if 'metadata failed' in record['result'].get('message',''):break
                time.sleep(.01)
        self.assertEqual(Path(record['result']['output']).read_bytes(),encoded)
        self.assertIn('Output saved',record['result']['message'])
        self.assertIsNone(record['prepared'])

    def test_cross_filesystem_save(self):
        if not Path('/dev/shm').is_dir():self.skipTest('No second filesystem')
        with tempfile.TemporaryDirectory(dir='/dev/shm',prefix='media-save-test-') as temp:
            folder=Path(temp)
            if folder.stat().st_dev==self.output.stat().st_dev:self.skipTest('No second filesystem')
            key,path,encoded=self.failed_encode()
            with patch('jobs.subprocess.Popen',side_effect=AssertionError('Encoder must not restart')):
                self.queue.action(dict(action='retry_save',id=key,folder=str(folder)))
                record=self.wait(key,'completed')
            self.assertEqual(Path(record['result']['output']).read_bytes(),encoded)
            self.assertFalse(path.exists());self.assertFalse(list(folder.glob('.media-tools-save-*')))


if __name__=='__main__':unittest.main()
