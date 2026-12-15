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
