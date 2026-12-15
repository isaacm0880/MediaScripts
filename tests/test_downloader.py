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
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'lib'))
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
        import time
        from unittest.mock import Mock
        d.settings({'removeCompletedHours':1})
        manager=Mock();record=dict(id='fixture',tool='downloader',status='completed',data={'action':'analyse'},created=1,elapsed=0,completed=time.time());manager.all.return_value=[record]
        self.assertFalse(d.dispatch({'action':'jobs'},manager,None)['jobs'][0].get('hideFromQueue',False))
        record['completed']=time.time()-7200
        self.assertTrue(d.dispatch({'action':'jobs'},manager,None)['jobs'][0]['hideFromQueue'])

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
    def test_audio_format_matrix_and_stream_copy(self):
        import subprocess as sp
        import download_transfer as transfer
        key=d.start_analysis(self.origin+'/fixture.mp4');analysis=self.root/'analysis';analysis.mkdir();d.analyse({'id':key},analysis,lambda p:None)
        item=d.api(dict(action='entries',id=key))['entries'][0]
        expected={'original':'aac','mp3':'mp3','wav':'pcm_s16le','aac':'aac','m4a':'aac','opus':'opus'}
        for extension,codec in expected.items():
            work=self.root/extension;work.mkdir()
            options=dict(mode='audio',audioFormat=extension)
            if extension=='opus':options.update(audioBitrate=96,sampleRate=48000,channels=1)
            task=transfer.create(item['id'],options,self.root);result=transfer.process(dict(action='download',id=task),work,lambda p:None);path=Path(result['output'])/result['files'][0];data=transfer.probe(path)
            self.assertEqual(data['streams'][0]['codec_name'],codec)
            if extension in ('original','m4a'):
                def audiohash(p):return sp.check_output(['ffmpeg','-v','error','-i',str(p),'-map','0:a:0','-c','copy','-f','hash','-'])
                self.assertEqual(audiohash(path),audiohash(self.root/'fixture.mp4'))
            if extension=='opus':self.assertEqual(data['streams'][0]['sample_rate'],'48000');self.assertEqual(data['streams'][0]['channels'],1)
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
        first=next(target.glob('*.mkv'))
        with first.open('ab') as f:f.write(b'changed')
        with self.assertRaisesRegex(ValueError,'modified'):recover_publication(task)
    def test_interrupted_queue_retains_checkpoint_and_scoped_music_transfer(self):
        import download_transfer as transfer
        from jobs import Jobs
        import time
        jobs=Jobs(self.root/'queue')
        try:
            key=d.start_analysis(self.origin+'/fixture.mp4');work=self.root/'analysis';work.mkdir();d.analyse({'id':key},work,lambda p:None)
            item=d.api(dict(action='entries',id=key))['entries'][0]
            task=transfer.create(item['id'],dict(mode='audio',audioFormat='flac',rateLimit=4000,postMusic=True),self.root)
            job=jobs.submit('downloader',dict(action='download',id=task),self.root)['job']
            for _ in range(250):
                if jobs.get(job).get('stage')=='downloading':break
                time.sleep(.02)
            jobs.close();jobs=None
            self.assertTrue(list(self.root.glob('.media-tools-*/transfer/*.part')))
            jobs=Jobs(self.root/'queue');self.assertEqual(jobs.get(job)['status'],'interrupted')
            record=d.get('tasks',task);record['options']['rateLimit']=0;d.put('tasks',task,record)
            jobs.action(dict(action='retry',id=job));done=self.wait(jobs,job,('completed','failed'));self.assertEqual(done['status'],'completed',done)
            import music
            with music.db() as c:roots=[r[0] for r in c.execute('SELECT path FROM roots')]
            self.assertEqual(roots,[done['result']['output']])
        finally:
            if jobs:jobs.close()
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

class Advanced(Transfers):
    # Inherit the disposable HTTP/media setup; test methods below exercise
    # offline extractor metadata while the actual transfer/FFmpeg are unmocked.
    test_audio_format_matrix_and_stream_copy=None
    test_real_analysis_transfer_and_audio=None
    test_interrupted_queue_retains_checkpoint_and_scoped_music_transfer=None
    test_cancel_pause_retry_checkpoints=None
    test_shared_lane_publication_archive_and_recovery=None
    def fixture(self):
        import copy
        import subprocess as sp
        from contextlib import contextmanager
        self.srt=self.root/'words.srt';self.srt.write_text('1\n00:00:00,100 --> 00:00:01,800\n你好 · café 🌍\n',encoding='utf8')
        sp.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=blue:s=96x96','-frames:v','1',str(self.root/'cover.jpg')],check=True)
        info=dict(id='offline',title='你好 café',extractor='generic',extractor_key='Generic',webpage_url=self.origin+'/fixture.mp4',duration=2,upload_date='20210101',timestamp=1609459200,uploader='Permitted synthetic fixture',description='Unicode 你好',chapters=[dict(start_time=0,end_time=1,title='One'),dict(start_time=1,end_time=2,title='Two')],thumbnail=self.origin+'/cover.jpg',thumbnails=[dict(url=self.origin+'/cover.jpg',width=96,height=96)],subtitles={'zh':[dict(url=self.origin+'/words.srt',ext='srt')]},formats=[dict(format_id='av',url=self.origin+'/fixture.mp4',ext='mp4',vcodec='avc1',acodec='mp4a',width=160,height=90,fps=12,protocol='http')])
        original=security.guarded_ydl
        @contextmanager
        def factory(options):
            with original(options) as ydl:
                ydl.extract_info=lambda *args,**kwargs:copy.deepcopy(info)
                yield ydl
        return patch('download_security.guarded_ydl',factory)
    def test_artwork_unicode_subtitles_and_chapters(self):
        import download_transfer as transfer
        with self.fixture():
            key=d.start_analysis(self.origin+'/fixture.mp4');work=self.root/'work';work.mkdir();d.analyse({'id':key},work,lambda p:None)
            item=d.api(dict(action='entries',id=key))['entries'][0];self.assertTrue(item['thumbnail'].startswith('/downloader/asset/'))
            task=transfer.create(item['id'],dict(container='mp4',embedThumbnail=True,saveThumbnail=True,subtitles=['zh'],embedSubtitles=True,description=True,infoJSON=True),self.root)
            result=transfer.process(dict(action='download',id=task),work,lambda p:None);output=Path(result['output']);mediafile=next(output.glob('*.mp4'))
            check=transfer.probe(mediafile)
            self.assertTrue(any(s.get('disposition',{}).get('attached_pic') for s in check['streams']),check)
            self.assertTrue(any(s['codec_type']=='subtitle' for s in check['streams']),check)
            self.assertEqual(check['format']['tags']['title'],'你好 café')
            self.assertEqual(int(mediafile.stat().st_mtime),1609459200)
            self.assertTrue(list(output.glob('*.jpg')));self.assertIn('你好',next(output.glob('*.srt')).read_text())
            task=transfer.create(item['id'],dict(mode='audio',audioFormat='flac',embedThumbnail=True),self.root);audio=self.root/'flac';audio.mkdir()
            result=transfer.process(dict(action='download',id=task),audio,lambda p:None)
            from mutagen.flac import FLAC
            self.assertEqual(len(FLAC(next(Path(result['output']).glob('*.flac'))).pictures),1)
            task=transfer.create(item['id'],dict(chapters=[1],splitChapters=True),self.root);chap=self.root/'chapter';chap.mkdir()
            result=transfer.process(dict(action='download',id=task),chap,lambda p:None);check=transfer.probe(next(Path(result['output']).glob('*.mkv')))
            self.assertAlmostEqual(float(check['format']['duration']),1,delta=.15)
    def test_framecut_and_workbench_workflows(self):
        import subprocess as sp
        import download_transfer as transfer
        letter=self.root/'letter.mp4'
        sp.run(['ffmpeg','-v','error','-i',str(self.root/'fixture.mp4'),'-vf','pad=160:120:0:14:black','-c:v','libx264','-c:a','copy',str(letter)],check=True)
        key=d.start_analysis(self.origin+'/letter.mp4');analysis=self.root/'analysis';analysis.mkdir();d.analyse({'id':key},analysis,lambda p:None)
        item=d.api(dict(action='entries',id=key))['entries'][0]
        for name,workflow in [('crop',[dict(tool='crop'),dict(tool='resolve')]),('proxy',[dict(tool='video',options={'operation':'proxy'})])]:
            work=self.root/name;work.mkdir();task=transfer.create(item['id'],dict(workflow=workflow),self.root)
            result=transfer.process(dict(action='download',id=task),work,lambda p:None);output=Path(result['output'])
            if name=='crop':
                check=transfer.probe(next(output.glob('*.mov')));self.assertLess(next(s['height'] for s in check['streams'] if s['codec_type']=='video'),120)
            else:
                proxies=[p for p in output.glob('*.mkv') if p.name not in [output.name+'.mkv']]
                self.assertEqual(len(proxies),1)
                check=transfer.probe(proxies[0]);self.assertEqual(next(s['avg_frame_rate'] for s in check['streams'] if s['codec_type']=='video'),'30/1')
    def test_workflow_and_all_audio_streams_preserved(self):
        import subprocess as sp
        import download_transfer as transfer
        multi=self.root/'multi.mp4'
        sp.run(['ffmpeg','-v','error','-i',str(self.root/'fixture.mp4'),'-f','lavfi','-i','sine=f=880:d=2','-map','0:v','-map','0:a','-map','1:a','-metadata:s:a:0','language=eng','-metadata:s:a:1','language=jpn','-c:v','copy','-c:a','aac',str(multi)],check=True)
        key=d.start_analysis(self.origin+'/multi.mp4');work=self.root/'work';work.mkdir();d.analyse({'id':key},work,lambda p:None)
        item=d.api(dict(action='entries',id=key))['entries'][0]
        task=transfer.create(item['id'],dict(workflow=[dict(tool='resolve')]),self.root)
        result=transfer.process(dict(action='download',id=task),work,lambda p:None);output=Path(result['output'])
        original=transfer.probe(next(output.glob('*.mkv')));converted=transfer.probe(next(output.glob('*.mov')))
        self.assertEqual(len([s for s in original['streams'] if s['codec_type']=='audio']),2)
        self.assertEqual([s['codec_name'] for s in converted['streams'] if s['codec_type']=='audio'],['pcm_s16le','pcm_s16le'])
        self.assertEqual([s.get('tags',{}).get('language') for s in original['streams'] if s['codec_type']=='audio'],['eng','jpn'])

class Playlists(Foundations):
    test_actual_http_and_redirect_guard=None
    test_metadata_is_safe=None
    test_secret_redaction_and_memfd=None
    test_settings_formats_and_names=None
    def test_offline_playlist_ranges_all_pages_and_preferences(self):
        import copy
        from contextlib import contextmanager
        from unittest.mock import Mock
        playlist=dict(_type='playlist',id='fixture-list',title='Synthetic playlist',entries=[None if i==3 else dict(_type='url',id=str(i),url='https://example.com/'+str(i),title='Track '+str(i),ie_key='Generic') for i in range(1,126)])
        @contextmanager
        def factory(options):
            yield Mock(extract_info=lambda *args,**kwargs:copy.deepcopy(playlist))
        with patch('download_security.addresses',return_value=[]),patch('download_security.guarded_ydl',factory):
            key=d.start_analysis('https://example.com/playlist');d.analyse(dict(id=key),self.root,lambda p:None)
        result=d.api(dict(action='entries',id=key,offset=100));self.assertEqual(result['total'],125);self.assertEqual(result['entries'][0]['position'],101)
        manager=Mock();manager.submit.return_value={'job':'fixture'}
        with patch('download_transfer.create',return_value='task') as create:
            result=d.dispatch(dict(action='download',analysis=key,all=True,options={},folder=str(self.root)),manager,None)
            self.assertEqual(create.call_count,124);self.assertEqual(len(result['jobs']),124)
        with patch('download_transfer.create',return_value='task') as create:
            d.dispatch(dict(action='download',analysis=key,ranges='101-105,125',options={},folder=str(self.root)),manager,None)
            self.assertEqual(create.call_count,6)
        d.api(dict(action='presets',operation='save',name='Offline preset',options={'height':1080,'credential':'a'*32}))
        self.assertIsNone(d.api(dict(action='presets'))['presets']['Offline preset']['credential'])
        # Re-analysis does not duplicate earlier entries.
        with patch('download_security.addresses',return_value=[]),patch('download_security.guarded_ydl',factory):d.analyse(dict(id=key),self.root,lambda p:None)
        self.assertEqual(d.api(dict(action='entries',id=key))['total'],125)

if __name__=='__main__':unittest.main()
