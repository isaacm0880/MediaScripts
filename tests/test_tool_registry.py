"""Phase 8A catalogue validation and extension-contract checks; no media/model access."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'lib'))
from tool_registry import CATALOGUE, REGISTRY, Registry
from dashboard import system_info


class Definitions(unittest.TestCase):
    def document(self):
        return json.loads(CATALOGUE.read_text())

    def test_existing_ids_navigation_aliases_and_folders(self):
        self.assertEqual(set(REGISTRY.ids(route=True)),set('ai downloader video scenepack music convert resolve crop studio image background audio png trim cover square queue keyboard presence settings'.split()))
        self.assertEqual([[m['id'] for m in REGISTRY.modules if m['navigation'] and m['category']==c['id']]
                          for c in REGISTRY.categories],
                         [['ai','downloader','scenepack','video','crop','convert'],
                          ['image','background','trim','cover'],['music','studio','audio'],['presence']])
        for old,target in [('resolve','convert'),('png','image'),('square','cover'),('keyboard','presence')]:
            self.assertEqual(REGISTRY.get(old)['alias'],target)
        self.assertEqual(set(REGISTRY.folder_keys),set('default ai downloader download_audio scenepack video studio image background audio crop convert resolve png trim cover square'.split()))

    def test_duplicate_and_invalid_definitions(self):
        mutations=[('duplicate tool ID',lambda d:d['modules'].append(copy.deepcopy(d['modules'][0]))),
                   ('unknown category',lambda d:d['modules'][0].update(category='absent')),
                   ('unknown category',lambda d:d['modules'][0].update(category=[])),
                   ('unknown adapter',lambda d:d['modules'][0].update(adapter='external')),
                   ('invalid tool ID',lambda d:d['modules'][0].update(id='../escape')),
                   ('local HTML',lambda d:d['modules'][0].update(page='../escape.html')),
                   ('alias must target',lambda d:next(m for m in d['modules'] if m['id']=='resolve').update(alias='missing')),
                   ('must be boolean',lambda d:d['modules'][0].update(queue='yes')),
                   ('invalid dependency',lambda d:d['modules'][0]['dependencies'][0].update(kind=[])),
                   ('duplicate category',lambda d:d['categories'].append(copy.deepcopy(d['categories'][0])))]
        for message,mutate in mutations:
            with self.subTest(message=message):
                document=self.document();mutate(document)
                with self.assertRaisesRegex(ValueError,message):Registry(document)
        with self.assertRaisesRegex(ValueError,'Unknown tool ID'):REGISTRY.get('absent')
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'invalid.json';path.write_text('{')
            with self.assertRaisesRegex(ValueError,'Module registry'):Registry.load(path)
            path.write_text(json.dumps(self.document()))
            with self.assertRaisesRegex(ValueError,'missing shipped resource'):Registry.load(path)

    def test_missing_dependencies_are_reported_without_execution(self):
        with patch.object(system_info.shutil,'which',return_value=None), \
                patch.object(system_info,'model',return_value=None), \
                patch('importlib.util.find_spec',return_value=None), \
                patch.object(system_info.subprocess,'run') as execute:
            payload=REGISTRY.payload(availability=True)
            modules={m['id']:m for m in payload['modules']}
            self.assertFalse(modules['convert']['availability']['available'])
            self.assertFalse(modules['background']['availability']['available'])
            self.assertFalse(modules['music']['availability']['available'])
            self.assertTrue(modules['settings']['availability']['available'])
            execute.assert_not_called()
        # An optional missing picker must not make the core converter unavailable.
        with patch.object(system_info.shutil,'which',side_effect=lambda n:None if n=='kdialog' else '/fixture/'+n), \
                patch.object(system_info,'model',return_value=None):
            converted=next(m for m in REGISTRY.payload(availability=True)['modules'] if m['id']=='convert')
            self.assertTrue(converted['availability']['available'])
            picker=next(d for d in converted['availability']['dependencies'] if d['name']=='kdialog')
            self.assertFalse(picker['available']);self.assertTrue(picker['optional'])


class ExtensionContract(unittest.TestCase):
    """A disposable installation adds only a definition, page and backend."""
    def test_new_workspace_routes_settings_queue_and_legacy_entries(self):
        import os
        import shutil
        import subprocess as sp
        import time
        from urllib.request import Request, urlopen
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            shutil.copytree(ROOT/'lib',root/'lib',ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
            catalogue=root/'lib/dashboard/modules.json'
            document=json.loads(catalogue.read_text())
            document['modules'].append(dict(id='fixture-tool',name='Fixture tool',description='Disposable registration fixture',
                icon='',category='images',navigation=True,view='iframe',url='/fixture-tool/',adapter='workspace',
                route=True,queue=True,exporter=False,export_folder=True,backend='fixture_backend',page='fixture.html',
                dependencies=[dict(kind='command',name='phase8-uninstalled-fixture-command',optional=False)]))
            catalogue.write_text(json.dumps(document))
            (root/'lib/dashboard/fixture.html').write_text('<!doctype html><title>Fixture tool</title>')
            (root/'lib/dashboard/fixture_backend.py').write_text('''from pathlib import Path
def api(data): return dict(message="fixture API", action=data['action'])
def process(data, work, progress):
    progress(50)
    output=work/'fixture-result.txt'
    output.write_bytes(Path(data['path']).read_bytes())
    return dict(output=str(output))
''')
            env=dict(os.environ,HOME=tmp,XDG_CONFIG_HOME=str(root/'config'),XDG_STATE_HOME=str(root/'state'),
                     BROWSER='true',U2NET_HOME=str(root/'models'))
            def start():
                proc=sp.Popen([sys.executable,str(root/'lib/dashboard/server.py')],env=env,
                              stdout=sp.PIPE,stderr=sp.DEVNULL)
                return proc,proc.stdout.readline().decode().split()[0]
            proc,url=start()
            def api(path,data=None):
                request=Request(url+path,json.dumps(data).encode() if data is not None else None,
                                headers={'Origin':url,'Content-Type':'application/json'})
                with urlopen(request,timeout=15) as response:
                    result=json.load(response)
                self.assertNotIn('error',result)
                return result
            def stop():
                proc.terminate();proc.wait(timeout=15);proc.stdout.close()
            try:
                payload=api('/registry.json')
                definition=next(m for m in payload['modules'] if m['id']=='fixture-tool')
                self.assertFalse(definition['availability']['available'])
                self.assertIn('fixture-tool',payload['export_folders'])
                with urlopen(url+'/') as response:
                    page=response.read().decode()
                    self.assertNotIn('/*MODULE_REGISTRY*/null',page)
                    self.assertIn('Fixture tool',page)
                with urlopen(url+'/fixture-tool/') as response:self.assertIn(b'Fixture tool',response.read())
                self.assertEqual(api('/fixture-tool/api',dict(action='inspect'))['message'],'fixture API')
                folders=api('/settings/api',dict(action='load'))['folders']
                folders['fixture-tool']=str(root)
                api('/settings/api',dict(action='save',folders=folders))
                source=root/'disposable.txt';source.write_text('synthetic extension fixture')
                job=api('/fixture-tool/api',dict(action='enqueue',path=str(source)))['job']
                for _ in range(100):
                    status=api('/convert/status/'+job)
                    if status['result']:break
                    time.sleep(.05)
                self.assertNotIn('error',status['result'])
                self.assertEqual(Path(status['result']['output']).read_bytes(),source.read_bytes())
                api('/queue/api',dict(action='preset',id=job,name='Fixture preset'))
                for old in ('png','square','cover','presence','keyboard'):
                    with urlopen(url+'/'+old+'/') as response:self.assertTrue(response.url.endswith('/#'+old))
                for path,marker in [('/convert/',b'const resolveMode=false'),('/resolve/',b'const resolveMode=true'),
                                    ('/music/enrich.js',b'function'),('/scenepack/characters.js',b'function')]:
                    with urlopen(url+path) as response:self.assertIn(marker,response.read())
                stop();proc,url=start()
                history=api('/queue/api',dict(action='list'))
                self.assertEqual(history['presets']['Fixture preset']['tool'],'fixture-tool')
                self.assertEqual(next(j for j in history['jobs'] if j['id']==job)['status'],'completed')
                self.assertEqual(api('/settings/api',dict(action='load'))['folders']['fixture-tool'],str(root))
            finally:
                stop()
