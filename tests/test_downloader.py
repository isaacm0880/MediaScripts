"""Disposable downloader fixtures: real local HTTP, no real profiles or collections."""
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'lib/dashboard'))
import downloader as d
import download_security as security
import download_formats as formats

class Foundations(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.root=Path(temp.name)
        env=patch.dict(os.environ,XDG_STATE_HOME=str(self.root/'state'),XDG_CONFIG_HOME=str(self.root/'config'));env.start();self.addCleanup(env.stop)
    def test_settings_formats_and_names(self):
        opts=d.settings({'height':720,'template':'{uploader}/{title} [{id}]'})
        self.assertEqual(d.settings()['height'],720)
        info={'title':'../你好?','id':'x','uploader':'A/B','formats':[dict(format_id='v',height=720,vcodec='avc1',acodec='none',ext='mp4'),dict(format_id='a',vcodec='none',acodec='mp4a',ext='m4a')]}
        plan=formats.preview(info,opts);self.assertEqual(plan['format'],'v+a');self.assertNotIn('../',plan['filename'])
        with self.assertRaisesRegex(ValueError,'audio'):formats.preview({**info,'formats':info['formats'][:1]},opts)
        with self.assertRaises(ValueError):d.clean_options({'template':'../{title}'})
        with self.assertRaises(ValueError):d.clean_options({'template':'{title.__class__}'})
        with self.assertRaises(ValueError):d.clean_options({'exactFormats':['v/a']})
        with self.assertRaises(ValueError):formats.preview(info,{**opts,'exactFormats':['gone']})
    def test_actual_http_and_redirect_guard(self):
        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path=='/redirect':self.send_response(302);self.send_header('Location','http://127.0.0.1:1/private');self.end_headers()
                else:self.send_response(200);self.end_headers();self.wfile.write(b'fixture')
            def log_message(self,*a):pass
        server=ThreadingHTTPServer(('127.0.0.1',0),H);threading.Thread(target=server.serve_forever,daemon=True).start();self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        origin=f'http://127.0.0.1:{server.server_port}'
        with patch.dict(os.environ,MEDIA_DOWNLOADER_TEST_ORIGIN=origin):
            with security.guarded_ydl({'quiet':True}) as y:
                self.assertEqual(y.urlopen(origin).read(),b'fixture')
                with self.assertRaises(Exception):y.urlopen(origin+'/redirect')
            with self.assertRaises(ValueError):security.check_url('http://127.0.0.1:1/private')
        with self.assertRaises(ValueError):security.check_url(origin)
        with self.assertRaises(ValueError):security.basic_url('https://user:pass@example.com')
    def test_secret_redaction_and_memfd(self):
        self.assertNotIn('hidden',security.redact('password=hidden https://example.com/?token=hidden'))
        fd,path=security.cookie_fd('# Netscape HTTP Cookie File\n');self.assertTrue(Path(path).exists());os.close(fd);self.assertFalse(Path(path).exists())
        with patch('download_security.secret_backend',side_effect=ValueError('locked')):
            with self.assertRaisesRegex(ValueError,'plaintext'):security.put_secret('fixture',{'password':'not-real'})
    def test_metadata_is_safe(self):
        value=d.public_info(dict(id='x',title='Fixture',url='https://example.com/?token=hidden',webpage_url='https://example.com/?token=hidden',http_headers={'Authorization':'hidden'},formats=[{'format_id':'v','url':'https://example.com/secret','http_headers':{'Authorization':'hidden'}}]))
        self.assertNotIn('hidden',json.dumps(value));self.assertNotIn('http_headers',json.dumps(value))

if __name__=='__main__':unittest.main()

class Transfers(unittest.TestCase):
    def setUp(self):
        Foundations.setUp(self)
        env=patch.dict(os.environ,XDG_DATA_HOME=str(self.root/'data'));env.start();self.addCleanup(env.stop)
        import subprocess as sp
        from http.server import SimpleHTTPRequestHandler
        from functools import partial
        sp.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=s=160x90:r=12:d=2','-f','lavfi','-i','sine=d=2','-c:v','libx264','-c:a','aac',str(self.root/'fixture.mp4')],check=True)
        class H(SimpleHTTPRequestHandler):
            def log_message(self,*a):pass
        self.http=ThreadingHTTPServer(('127.0.0.1',0),partial(H,directory=self.root));threading.Thread(target=self.http.serve_forever,daemon=True).start();self.addCleanup(self.http.server_close);self.addCleanup(self.http.shutdown)
        self.origin=f'http://127.0.0.1:{self.http.server_port}'
        env=patch.dict(os.environ,MEDIA_DOWNLOADER_TEST_ORIGIN=self.origin);env.start();self.addCleanup(env.stop)
    def test_real_analysis_transfer_and_audio(self):
        import download_transfer as transfer
        key=d.start_analysis(self.origin+'/fixture.mp4');work=self.root/'work';work.mkdir()
        d.analyse({'id':key},work,lambda p:None)
        entries=d.api(dict(action='entries',id=key))['entries'];self.assertEqual(len(entries),1)
        task=transfer.create(entries[0]['id'],{},self.root)
        result=transfer.process(dict(action='download',id=task),work,lambda p:None)
        output=Path(result['output']);self.assertEqual(len(list(output.glob('*.mkv'))),1)
        check=transfer.probe(next(output.glob('*.mkv')));self.assertEqual({s['codec_type'] for s in check['streams']},{'video','audio'})
        second=self.root/'audio';second.mkdir()
        task=transfer.create(entries[0]['id'],{'mode':'audio','audioFormat':'flac'},self.root)
        result=transfer.process(dict(action='download',id=task),second,lambda p:None)
        self.assertEqual(transfer.probe(next(Path(result['output']).glob('*.flac')))['streams'][0]['codec_name'],'flac')
    def wait(self,jobs,key,states):
        import time
        for _ in range(400):
            job=jobs.get(key)
            if job['status'] in states:return job
            time.sleep(.03)
        self.fail(job)
    def test_shared_lane_publication_archive_and_recovery(self):
        import download_transfer as transfer
        from jobs import Jobs
        jobs=Jobs(self.root/'queue');self.addCleanup(jobs.close)
        key=d.start_analysis(self.origin+'/fixture.mp4')
        job=jobs.submit('downloader',dict(action='analyse',id=key),d.home())['job']
        done=self.wait(jobs,job,('completed','failed'));self.assertEqual(done['status'],'completed',done)
        item=d.api(dict(action='entries',id=key))['entries'][0]
        task=transfer.create(item['id'],{},self.root)
        job=jobs.submit('downloader',dict(action='download',id=task),self.root)['job']
        done=self.wait(jobs,job,('completed','failed'));self.assertEqual(done['status'],'completed',done)
        target=Path(done['result']['output']);self.assertTrue(target.is_dir())
        from download_lane import recover_publication
        self.assertEqual(recover_publication(task)['output'],str(target))
        second=transfer.create(item['id'],{},self.root)
        job2=jobs.submit('downloader',dict(action='download',id=second),self.root)['job']
        done=self.wait(jobs,job2,('completed','failed'));self.assertTrue(done['result'].get('archive'),done)
        # A user-modified published file cannot be silently overwritten during recovery.
        first=target/done.get('result',{}).get('files',[''])[0] if False else next(target.glob('*.mkv'))
        with first.open('ab') as f:f.write(b'changed')
        with self.assertRaisesRegex(ValueError,'modified'):recover_publication(task)
    def test_cancel_pause_retry_checkpoints(self):
        import download_transfer as transfer
        from jobs import Jobs
        import time
        jobs=Jobs(self.root/'queue');self.addCleanup(jobs.close)
        key=d.start_analysis(self.origin+'/fixture.mp4');work=self.root/'analysis';work.mkdir();d.analyse({'id':key},work,lambda p:None)
        item=d.api(dict(action='entries',id=key))['entries'][0]
        task=transfer.create(item['id'],{'rateLimit':4000},self.root)
        job=jobs.submit('downloader',dict(action='download',id=task),self.root)['job']
        for _ in range(250):
            record=jobs.get(job)
            if record.get('stage')=='downloading':break
            if record['status']=='failed':self.fail(record)
            time.sleep(.02)
        self.assertEqual(record.get('stage'),'downloading',record)
        jobs.action(dict(action='pause',id=job));self.assertEqual(jobs.get(job)['status'],'paused')
        jobs.action(dict(action='resume',id=job));self.assertEqual(jobs.get(job)['status'],'running')
        jobs.action(dict(action='cancel',id=job));self.wait(jobs,job,('cancelled',))
        for _ in range(100):
            if job not in jobs.downloads.threads:break
            time.sleep(.02)
        self.assertTrue(list(self.root.glob('.media-tools-*/transfer/*.part')))
        stored=d.get('tasks',task);stored['options']['rateLimit']=0;d.put('tasks',task,stored)
        jobs.action(dict(action='retry',id=job));done=self.wait(jobs,job,('completed','failed'));self.assertEqual(done['status'],'completed',done)
