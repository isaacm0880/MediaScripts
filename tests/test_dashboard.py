"""Smoke tests for the local dashboard. No active KDE session needed."""
import json
import os
import shutil
from pathlib import Path
import subprocess as sp
import tempfile
import time
import unittest
from urllib.request import Request, urlopen
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[1]


class Dashboard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.folder = Path(cls.tmp.name)
        cls.clip = cls.folder/'clip.mp4'
        cls.image = cls.folder/'border.jpg'
        sp.run(['magick','-size','120x90','xc:blue','-bordercolor','black','-border','10',str(cls.image)],check=True)
        sp.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=s=320x240:d=1',
                '-f','lavfi','-i','sine=d=1','-i',str(cls.image),'-map','0','-map','1',
                '-map','2','-c:v:1','copy','-disposition:v:1','attached_pic',str(cls.clip)],check=True)
        cls.proc = sp.Popen(['bash',str(ROOT/'bin/media-tools-web')],stdout=sp.PIPE,
                            env=dict(os.environ, XDG_STATE_HOME=str(cls.folder), XDG_CONFIG_HOME=str(cls.folder/'.config'), BROWSER='true', HOME=str(cls.folder)))
        cls.addClassCleanup(cls.proc.stdout.close)
        cls.addClassCleanup(cls.proc.wait)
        cls.addClassCleanup(cls.proc.terminate)
        cls.url = cls.proc.stdout.readline().decode().split()[0]

    def api(self,route,**data):
        req = Request(self.url+route,json.dumps(data).encode() if data else None,
                      headers={'Origin':self.url,'Content-Type':'application/json'})
        with urlopen(req,timeout=20) as r:
            result=json.load(r)
        self.assertNotIn('error',result)
        return result

    def test_pages(self):
        for route,marker in [('/',b'MediaScripts'),('/convert/',b'const resolveMode=false'),
                             ('/resolve/',b'const resolveMode=true'),('/crop/',b'Framecut')]:
            with urlopen(self.url+route) as r:
                self.assertEqual(r.headers['X-Frame-Options'],'DENY' if route=='/' else 'SAMEORIGIN')
                self.assertIn(marker,r.read())
        with self.assertRaises(HTTPError) as err:
            urlopen(Request(self.url+'/keyboard/api',b'{}',headers={'Content-Type':'application/json'}))
        self.assertEqual(err.exception.code,403)
        self.assertFalse(self.api('/presence/api',action='status').get('running'))

    def test_export(self):
        for tool in ('png','trim','cover','square','png'):
            src=self.clip if tool in ('cover','square') else self.image
            r=self.api('/'+tool+'/api',action='export',path=str(src),tolerance=8)
            file=Path(r['message'].removeprefix('Saved '))
            self.assertTrue(file.is_file(),r)
            dims=sp.check_output(['magick','identify','-format','%wx%h',str(file)]).decode()
            self.assertEqual(dims,{'png':'140x110','trim':'120x90','square':'110x110','cover':'140x110'}[tool])
        self.assertTrue((self.folder/'border (2).png').exists())

    def test_video(self):
        for tool in ('convert','resolve','crop'):
            job=self.api('/'+tool+'/api',action='export' if tool=='crop' else 'convert',
                         path=str(self.clip),profile='mp4',container='mov',video='copy',
                         audio='pcm_s16le',track='all',quality=18 if tool=='crop' else 'normal',
                         crop='320:180:0:30',encoder='x264')['job']
            for _ in range(150):
                time.sleep(.1)
                r=self.api('/'+tool+('/progress/' if tool=='crop' else '/status/')+job)
                result=r if tool=='crop' else r['result']
                if result and ('output' in result or 'error' in result):
                    break
            self.assertIn('output',result or {})
            self.assertTrue(Path(result['output']).is_file())

    def test_consolidated_media(self):
        import base64
        # Both cover previews must represent the same disposable embedded image.
        for tool, dimensions in [('cover','140x110'),('square','110x110')]:
            r=self.api('/'+tool+'/api',action='preview',path=str(self.clip))
            self.assertEqual(r['dimensions'],dimensions)
            self.assertTrue(base64.b64decode(r['after'].split(',')[1]).startswith(b'\x89PNG'))
        # Content detection, optional resize and metadata controls use the native PNG path.
        disguised=self.folder/'disguised.bin'
        disguised.write_bytes(self.image.read_bytes())
        r=self.api('/image/api',action='preview',path=str(disguised),format='png',native=True,
                   width=70,height=55,lock=True,strip=False,quality=85)
        self.assertEqual(r['dimensions'],'70x55')
        initial=self.api('/settings/api',action='load')['folders']
        png_folder=self.folder/'native-png-exports'
        png_folder.mkdir()
        try:
            self.api('/settings/api',action='save',folders=dict(initial,png=str(png_folder)))
            job=self.api('/image/api',action='enqueue',path=str(disguised),format='png',native=True,
                         width=70,height=55,lock=True,strip=False,quality=85)['job']
            for _ in range(100):
                time.sleep(.1)
                result=self.api('/convert/status/'+job)['result']
                if result:
                    break
            self.assertEqual(Path(result['output']).parent,png_folder)
        finally:
            self.api('/settings/api',action='save',folders=initial)
        # Select Resolve through the general endpoint and general conversion through the old one.
        for route,preset,extension in [('convert','resolve','.mov'),('resolve','general','.mp4')]:
            job=self.api('/'+route+'/api',action='convert',preset=preset,path=str(self.clip),
                         profile='mp4',container='mov',video='copy',audio='pcm_s24le',
                         track='all',quality='normal')['job']
            for _ in range(100):
                time.sleep(.1)
                r=self.api('/convert/status/'+job)
                if r['result']:
                    break
            self.assertNotIn('error',r['result'])
            output=Path(r['result']['output'])
            self.assertEqual(output.suffix,extension)
            sp.run(['ffmpeg','-v','error','-i',str(output),'-f','null','-'],check=True)
            if preset=='resolve':
                streams=json.loads(sp.check_output(['ffprobe','-v','error','-select_streams','a',
                                    '-show_entries','stream=codec_name','-of','json',str(output)]))['streams']
                self.assertEqual(streams[0]['codec_name'],'pcm_s24le')
        for old in ('png','square','cover','presence','keyboard'):
            with urlopen(self.url+'/'+old+'/') as response:
                self.assertTrue(response.url.endswith('/#'+old))

    def test_export_folders(self):
        initial=self.api('/settings/api',action='load')['folders']
        self.addCleanup(self.api,'/settings/api',action='save',folders=initial)
        shared=self.folder/'Shared exports'
        custom=self.folder/'Resolve files'
        for folder in (shared,custom):
            folder.mkdir()
        saved=dict(initial,default=str(shared),resolve=str(custom))
        self.api('/settings/api',action='save',folders=saved)
        with sp.Popen(['bash',str(ROOT/'bin/media-tools-web')],stdout=sp.PIPE,
                      env=dict(os.environ, XDG_STATE_HOME=str(self.folder), XDG_CONFIG_HOME=str(self.folder/'.config'),
                               BROWSER='true', HOME=str(self.folder))) as second:
            try:
                url=second.stdout.readline().decode().split()[0]
                req=Request(url+'/settings/api',b'{"action":"load"}',
                            headers={'Origin':url,'Content-Type':'application/json'})
                with urlopen(req) as response:
                    self.assertEqual(json.load(response)['folders'],saved)
            finally:
                second.terminate()
        invalid=dict(saved,default=str(self.folder/'missing'))
        req=Request(self.url+'/settings/api',json.dumps(dict(action='save',folders=invalid)).encode(),
                    headers={'Origin':self.url,'Content-Type':'application/json'})
        with urlopen(req) as response:
            self.assertIn('error',json.load(response))
        self.assertEqual(self.api('/settings/api',action='load')['folders'],saved)
        for name in ('png','trim','cover','square'):
            path=self.image if name in ('png','trim') else self.clip
            self.api('/'+name+'/api',action='export',path=str(path),tolerance=8)
        self.assertEqual(len(list(shared.iterdir())),4,list(shared.iterdir()))
        for tool in ('resolve','convert','crop'):
            req=Request(self.url+'/'+tool+'/drop',self.clip.read_bytes(),
                        headers={'Origin':self.url,'Content-Type':'application/octet-stream','X-Name':'clip.mp4'})
            with urlopen(req) as response:
                path=json.load(response)['path']
            job=self.api('/'+tool+'/api',action='export' if tool=='crop' else 'convert',
                         path=path,profile='mp4',container='mov',video='copy',
                         audio='pcm_s16le',track='all',quality=18 if tool=='crop' else 'normal',
                         crop='320:180:0:30',encoder='x264')['job']
            for _ in range(150):
                time.sleep(.1)
                r=self.api('/'+tool+('/progress/' if tool=='crop' else '/status/')+job)
                result=r if tool=='crop' else r['result']
                if result and ('output' in result or 'error' in result):
                    break
            self.assertIn('output',result or {})
            self.assertEqual(Path(result['output']).parent,custom if tool=='resolve' else shared)

    def test_shared_presence(self):
        import sys
        from unittest.mock import patch
        sys.path.insert(0,str(ROOT/'lib'))
        import media_settings
        with patch.dict(os.environ, XDG_CONFIG_HOME=str(self.folder/'.config')):
            path=media_settings.presence_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(dict(extra=42)))
            media_settings.save_settings(dict(app_id='1234567890123456789',image_key='logo',hide_project=True))
            loaded=self.api('/presence/api',action='settings')
            self.assertEqual(loaded['app_id'],'1234567890123456789')
            self.assertTrue(loaded['hide_project'])
            self.assertEqual(loaded['image_key'],'logo')
            self.api('/presence/api',action='save',id='98765',key='other',hide=False)
            self.assertEqual(media_settings.load_settings(),
                             dict(app_id='98765',image_key='other',hide_project=False,extra=42))
            with self.assertRaises(ValueError):
                media_settings.save_settings(dict(app_id='invalid',image_key='',hide_project=True))
            self.assertEqual(media_settings.load_settings()['app_id'],'98765')

    def test_shared_cli(self):
        config=self.folder/'.config/media-tools'
        config.mkdir(parents=True,exist_ok=True)
        out=self.folder/'output folder'
        out.mkdir()
        self.addCleanup(shutil.rmtree,config)
        (config/'resolve-convert.conf').write_text(
            'OUT_DIR="$HOME/output folder"\nPCM_BITS=24\nCONTAINER=mkv\nOUT_SUFFIX=" - Shared"\n')
        (config/'video-remove-borders.conf').write_text('ENCODER=x264\nQUALITY=19\n')
        (config/'image-to-png.conf').write_text('OUT_DIR="$HOME/output folder"\n')
        defaults=self.api('/resolve/api',action='probe',path=str(self.clip))['defaults']
        self.assertEqual(defaults['PCM_BITS'],'24')
        self.assertEqual(defaults['CONTAINER'],'mkv')
        job=self.api('/resolve/api',action='convert',path=str(self.clip),cli='audio')['job']
        for _ in range(100):
            time.sleep(.1)
            result=self.api('/resolve/status/'+job)['result']
            if result: break
        self.assertEqual(result.get('output'),str(out/'clip - Shared.mkv'),result)
        codec=sp.check_output(['ffprobe','-v','error','-select_streams','a:0','-show_entries',
                               'stream=codec_name','-of','csv=p=0',result['output']]).decode().strip()
        self.assertEqual(codec,'pcm_s24le')
        self.api('/png/api',action='export',path=str(self.image))
        self.assertTrue((out/'border.png').exists())
        crop=self.api('/crop/api',action='analyse',path=str(self.clip))['defaults']
        self.assertEqual((crop['ENCODER'],crop['QUALITY']),('x264','19'))


class DesktopControls(unittest.TestCase):
    def test_kde_and_presence(self):
        from unittest.mock import patch, Mock
        import importlib.util
        spec=importlib.util.spec_from_file_location('dashboard', ROOT/'lib/dashboard/server.py')
        dashboard=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(dashboard)
        with patch.object(dashboard,'run') as call:
            for action,method,modules in [('enable','unloadModule',''),('disable','loadModule','appmenu')]:
                call.side_effect=['true',modules]
                result=dashboard.desktop('keyboard',dict(action=action))
                self.assertEqual(result['running'],action=='enable')
                self.assertEqual(call.call_args_list[-2].args[-2:],('org.kde.kded6.'+method,'appmenu'))
            call.side_effect=['false']
            with self.assertRaisesRegex(ValueError,'declined'):
                dashboard.desktop('keyboard',dict(action='enable'))
            call.side_effect=['true','appmenu']
            with self.assertRaisesRegex(ValueError,'did not apply'):
                dashboard.desktop('keyboard',dict(action='enable'))
            call.side_effect=ValueError('D-Bus unavailable')
            with self.assertRaisesRegex(ValueError,'unavailable'):
                dashboard.desktop('keyboard',dict(action='status'))
        worker=Mock()
        worker.poll.return_value=None
        with patch.object(dashboard,'external_presence',return_value=False), \
                patch.object(dashboard.sp,'Popen',return_value=worker) as launch, \
                patch.object(dashboard,'presence_defaults',return_value=dict(
                    app_id='1234',image_key='logo',hide_project=True)):

            self.assertTrue(dashboard.desktop('presence',dict(action='start'))['running'])
            self.assertIn('--hide-project-name',launch.call_args.args[0])
            self.assertIn('1234',launch.call_args.args[0])
            self.assertIn('--image-key=logo',launch.call_args.args[0])
            dashboard.desktop('presence',dict(action='stop'))
            worker.terminate.assert_called_once()
        with patch.object(dashboard,'external_presence',return_value=True), \
                patch.object(dashboard.sp,'Popen') as launch:
            status=dashboard.desktop('presence',dict(action='start'))
            self.assertTrue(status['running'])
            self.assertFalse(status['controllable'])
            launch.assert_not_called()
