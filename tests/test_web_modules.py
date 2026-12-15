"""Web switches: isolated configuration and a disposable queued workspace."""
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'lib'))
import media_settings as settings


class Preferences(unittest.TestCase):
    def test_defaults_aliases_core_and_preservation(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{'XDG_CONFIG_HOME':tmp}):
            self.assertEqual(settings.module_preferences(),{})
            self.assertTrue(all(m['web_enabled'] for m in settings.web_registry()['modules']))
            existing=Path(tmp)/'untouched.json';existing.write_text('{"project":"preserve"}')
            settings.set_module_enabled('image',False)
            self.assertFalse(settings.module_state('png',settings.module_preferences())['web_enabled'])
            settings.set_module_enabled('png',True)
            self.assertFalse(settings.module_state('png',settings.module_preferences())['web_enabled'])
            settings.set_module_enabled('image',True)
            self.assertTrue(settings.module_state('png',settings.module_preferences())['web_enabled'])
            for id in ('settings','queue','download_audio'):
                with self.assertRaisesRegex(ValueError,'must remain accessible'):
                    settings.set_module_enabled(id,False)
            with self.assertRaisesRegex(ValueError,'boolean'):settings.set_module_enabled('image','false')
            with self.assertRaisesRegex(ValueError,'Unknown tool'):settings.set_module_enabled('unknown',False)
            preferences=settings.module_preferences();preferences['future-tool']=False
            settings.modules_file().write_text(json.dumps(dict(schema_version=1,enabled=preferences)))
            settings.set_module_enabled('audio',False)
            self.assertFalse(settings.module_preferences()['future-tool'])
            self.assertEqual(existing.read_text(),'{"project":"preserve"}')
            settings.modules_file().write_text('broken JSON')
            payload=settings.web_registry()
            self.assertTrue(payload['modules_error'])
            modules={m['id']:m for m in payload['modules']}
            self.assertTrue(modules['settings']['web_enabled']);self.assertTrue(modules['queue']['web_enabled'])
            self.assertFalse(modules['image']['web_enabled'])

    def test_concurrent_switch_updates_merge(self):
        from concurrent.futures import ThreadPoolExecutor
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{'XDG_CONFIG_HOME':tmp}):
            with ThreadPoolExecutor(2) as pool:
                list(pool.map(lambda id:settings.set_module_enabled(id,False),['image','audio']))
            self.assertEqual(settings.module_preferences(),dict(image=False,audio=False))


class WebEnforcement(unittest.TestCase):
    def test_existing_jobs_finish_and_disabled_routes_cannot_submit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            shutil.copytree(ROOT/'lib',root/'lib',ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
            catalogue=root/'lib/dashboard/modules.json';document=json.loads(catalogue.read_text())
            for id,backend in [('fixture-tool','fixture_backend'),('fixture-proxy','fixture_proxy')]:
                document['modules'].append(dict(id=id,name=id,description='Disposable test workspace',icon='',category='images',
                    navigation=True,view='iframe',url='/'+id+'/',adapter='workspace',route=True,queue=True,
                    export_folder=True,backend=backend,page='fixture.html',dependencies=[]))
            catalogue.write_text(json.dumps(document))
            (root/'lib/dashboard/fixture.html').write_text('<!doctype html><title>Disposable fixture</title>')
            (root/'lib/dashboard/fixture_backend.py').write_text('''from pathlib import Path
import time
def api(data): return dict(project="preserved fixture")
def process(data,work,progress):
    source=Path(data['path'])
    source.with_suffix('.started').touch()
    for _ in range(300):
        if source.with_suffix('.release').exists():break
        time.sleep(.02)
    else: raise ValueError('Fixture was not released')
    if data.get('fail'):raise ValueError('Deliberate fixture failure')
    out=work/'result.txt';out.write_bytes(source.read_bytes());return dict(output=str(out))
''')
            (root/'lib/dashboard/fixture_proxy.py').write_text('''def api(data):
    from __main__ import jobs
    if data['action']=='seed':
        job=dict(id='download-fixture',tool='downloader',data={},folder=data['folder'],status='failed',created=0,elapsed=0)
        jobs().save(job);return dict(job=job['id'])
    return jobs().submit('fixture-tool',data,data['folder'])
''')
            env=dict(os.environ,HOME=tmp,XDG_CONFIG_HOME=str(root/'config'),XDG_STATE_HOME=str(root/'state'),BROWSER='true',U2NET_HOME=str(root/'models'))
            def start():
                proc=sp.Popen([sys.executable,str(root/'lib/dashboard/server.py')],env=env,stdout=sp.PIPE,stderr=sp.DEVNULL)
                return proc,proc.stdout.readline().decode().split()[0]
            proc,url=start()
            def stop():
                proc.terminate();proc.wait(timeout=15);proc.stdout.close()
            def api(path,data=None,error=False):
                request=Request(url+path,json.dumps(data).encode() if data is not None else None,headers={'Origin':url,'Content-Type':'application/json'})
                try:
                    with urlopen(request,timeout=15) as response:result=json.load(response)
                except HTTPError as exc:
                    if not error:raise
                    self.assertEqual(exc.code,403)
                    with exc:result=json.load(exc)
                if error:self.assertEqual(result['code'],'module_disabled')
                else:self.assertNotIn('error',result)
                return result
            def toggle(id,on):return api('/settings/api',dict(action='modules',id=id,enabled=on))
            def history():return api('/queue/api',dict(action='list'))
            try:
                source=root/'disposable.txt';source.write_text('synthetic queued fixture')
                payload=dict(action='enqueue',path=str(source))
                first=api('/fixture-tool/api',payload)['job']
                for _ in range(150):
                    if source.with_suffix('.started').exists():break
                    time.sleep(.02)
                self.assertTrue(source.with_suffix('.started').exists())
                second=api('/fixture-tool/api',payload)['job']
                failed=api('/fixture-tool/api',dict(payload,fail=True))['job']
                api('/queue/api',dict(action='preset',id=first,name='Retained preset'))
                project=root/'state/preserved-project.json';project.write_text('{"draft":true}')
                before=history();toggle('fixture-tool',False)
                states={j['id']:j['status'] for j in history()['jobs']}
                self.assertEqual(states[first],'running');self.assertEqual(states[second],'queued')
                self.assertIn('Retained preset',history()['presets'])
                with self.assertRaises(HTTPError) as denied:
                    urlopen(url+'/fixture-tool/')
                self.assertEqual(denied.exception.code,403)
                self.assertIn(b'/#settings/modules',denied.exception.read())
                denied.exception.close()
                api('/fixture-tool/api',payload,error=True)
                api('/fixture-proxy/api',dict(payload,action='proxy',folder=str(root)),error=True)
                self.assertEqual(len(history()['jobs']),len(before['jobs']))
                download=api('/fixture-proxy/api',dict(action='seed',folder=str(root)))['job']
                toggle('downloader',False)
                for action in ('retry','restart'):
                    api('/queue/api',dict(action=action,id=download),error=True)
                self.assertEqual(next(j for j in history()['jobs'] if j['id']==download)['status'],'failed')
                # A legacy preset can cross from convert to resolve; enforce its destination too.
                toggle('resolve',False)
                api('/convert/api',dict(action='convert',preset='resolve',path=str(source)),error=True)
                toggle('image',False)
                api('/png/api',dict(action='enqueue',path=str(source)),error=True)
                # Status/history stay available even if the old converter polling namespace is off.
                toggle('convert',False)
                api('/convert/status/'+first)
                source.with_suffix('.release').touch()
                for _ in range(200):
                    jobs={j['id']:j for j in history()['jobs']}
                    if jobs[first]['status']=='completed' and jobs[second]['status']=='completed' and jobs[failed]['status']=='failed':break
                    time.sleep(.025)
                self.assertEqual(jobs[first]['status'],'completed');self.assertEqual(jobs[second]['status'],'completed')
                self.assertEqual(Path(jobs[second]['result']['output']).read_bytes(),source.read_bytes())
                api('/queue/api',dict(action='retry',id=failed),error=True)
                self.assertEqual(project.read_text(),'{"draft":true}')
                stop();proc,url=start()
                snapshot=api('/registry.json');by_id={m['id']:m for m in snapshot['modules']}
                self.assertFalse(by_id['fixture-tool']['web_enabled'])
                self.assertTrue(by_id['settings']['web_enabled']);self.assertTrue(by_id['queue']['web_enabled'])
                self.assertIn('Retained preset',history()['presets'])
                toggle('fixture-tool',True)
                self.assertEqual(api('/fixture-tool/api',dict(action='project'))['project'],'preserved fixture')
                again=api('/queue/api',dict(action='retry',id=failed))['job']
                self.assertNotEqual(again,failed)
                self.assertEqual(project.read_text(),'{"draft":true}')
            finally:
                stop()
