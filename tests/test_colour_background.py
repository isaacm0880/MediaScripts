"""Colour-based removal on disposable pixels; no model downloads or AI inference."""
import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'lib/dashboard'))
import images


def fixture(path):
    sp.run(['magick','-size','9x5','xc:white','-fill','black','-draw','rectangle 4,0 4,4',str(path)],check=True)


def pixels(path):
    raw=sp.check_output(['magick',str(path),'-depth','8','rgba:-'])
    return [tuple(raw[i:i+4]) for i in range(0,len(raw),4)]


class ColourRemoval(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
        self.source=self.root/'source.png';fixture(self.source)
        self.count=0

    def render(self,source=None,**options):
        self.count+=1;work=self.root/str(self.count);work.mkdir()
        return images.render('background',source or self.source,
                             dict(method='colour',colour='#ffffff',scope='contiguous',tolerance=0,feather=0)|options,work)

    def test_contiguous_global_and_selected_point(self):
        before=self.source.read_bytes()
        left=pixels(self.render());glob=pixels(self.render(scope='global'));right=pixels(self.render(x=1,y=1))
        self.assertEqual([left[i][3] for i in (18,22,26)],[0,255,255])
        self.assertEqual([glob[i][3] for i in (18,22,26)],[0,255,0])
        self.assertEqual([right[i][3] for i in (18,22,26)],[255,255,0])
        self.assertEqual(self.source.read_bytes(),before)

    def test_tolerance_and_manual_colour(self):
        source=self.root/'gradient.ppm';source.write_bytes(b'P6\n3 1\n255\n'+bytes([255,255,255,240,240,240,255,0,0]))
        exact=pixels(self.render(source,scope='global',tolerance=0))
        tolerant=pixels(self.render(source,scope='global',tolerance=15))
        red=pixels(self.render(source,scope='global',colour='#ff0000'))
        self.assertEqual([p[3] for p in exact],[0,255,255])
        self.assertEqual([p[3] for p in tolerant],[0,0,255])
        self.assertEqual([p[3] for p in red],[255,255,0])

    def test_feather_and_existing_alpha(self):
        source=self.root/'edge.png'
        sp.run(['magick','-size','21x9','xc:white','-fill','black','-draw','rectangle 10,0 20,8',str(source)],check=True)
        hard=pixels(self.render(source,scope='global'))
        soft=pixels(self.render(source,scope='global',feather=1.5))
        self.assertEqual([hard[4*21+i][3] for i in (9,10)],[0,255])
        self.assertTrue(all(0<soft[4*21+i][3]<255 for i in (9,10)))
        self.assertEqual([soft[4*21+i][3] for i in (0,20)],[0,255])
        transparent=self.root/'alpha.png'
        # Construct explicit alpha bytes without optional Python image libraries.
        rgba=bytearray(sp.check_output(['magick',str(source),'-depth','8','rgba:-']))
        for y in range(9):
            for x,alpha in ((14,128),(18,0)):
                rgba[(y*21+x)*4+3]=alpha
        sp.run(['magick','-size','21x9','-depth','8','rgba:-',str(transparent)],input=rgba,check=True)
        original=pixels(transparent);result=pixels(self.render(transparent,scope='global',feather=1.5))
        self.assertTrue(all(out[3]<=old[3] for out,old in zip(result,original)))
        self.assertEqual(result[4*21+18][3],0)
        self.assertEqual(result[4*21+14][3],128)
        self.assertEqual(result[4*21+14][:3],original[4*21+14][:3])

    def test_sampling_uses_full_resolution_and_validation(self):
        source=self.root/'wide.png'
        sp.run(['magick','-size','1801x3','xc:white','-fill','#123456','-draw','point 1700,1',str(source)],check=True)
        point=images.source_info(source,dict(x=1700.5/1801,y=.5),preview=True)
        self.assertEqual((point['pixelX'],point['pixelY'],point['colour']),(1700,1,'#123456'))
        self.assertTrue(base64.b64decode(point['before'].split(',')[1]).startswith(b'\x89PNG'))
        for options in (dict(colour='red'),dict(tolerance=-1),dict(tolerance='NaN'),dict(feather=51),dict(scope='bad'),dict(x=2),dict(colour='#000000')):
            with self.subTest(options=options),self.assertRaises(ValueError):self.render(**options)
        with self.assertRaisesRegex(ValueError,'Choose AI or colour'):self.render(method='unknown')

    def test_without_optional_python_packages_and_ai_dispatch(self):
        work=self.root/'lean';work.mkdir()
        script="import images;from pathlib import Path;images.render('background',Path(__import__('sys').argv[1]),dict(method='colour',scope='global'),Path(__import__('sys').argv[2]))"
        sp.run([sys.executable,'-S','-c',script,str(self.source),str(work)],check=True,
               env=dict(os.environ,PYTHONPATH=str(ROOT/'lib/dashboard'),U2NET_HOME=str(self.root/'absent'),MEDIA_AI_PYTHON='/no/optional/python'))
        self.assertEqual(pixels(work/'source-transparent.png')[0][3],0)
        # This checks legacy AI dispatch only, not neural inference.
        aiwork=self.root/'ai';aiwork.mkdir()
        with patch.object(images.system_info,'model',return_value=self.root/'fixture.onnx'), \
                patch.object(images.system_info,'ai_python',return_value='/fixture/python'),patch.object(images,'run') as run:
            output=images.render('background',self.source,{},aiwork)
            self.assertEqual(run.call_args.args[0],'/fixture/python')
            self.assertEqual(Path(run.call_args.args[1]).name,'mask.py')
            self.assertEqual(run.call_args.args[-1],output)
        with patch.object(images.system_info,'model',return_value=None),self.assertRaisesRegex(ValueError,'U²-Net missing'):
            images.render('background',self.source,dict(method='ai'),aiwork)


class ColourHTTP(unittest.TestCase):
    def test_preview_queue_folders_and_module_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/'source.png';fixture(source);original=hashlib.sha256(source.read_bytes()).digest()
            output=root/'exports';output.mkdir()
            proc=sp.Popen(['bash',str(ROOT/'bin/media-tools-web')],stdout=sp.PIPE,stderr=sp.DEVNULL,
                env=dict(os.environ,HOME=tmp,XDG_CONFIG_HOME=tmp,XDG_STATE_HOME=tmp,BROWSER='true',
                         U2NET_HOME=str(root/'absent'),MEDIA_AI_PYTHON='/no/optional/python'))
            try:
                url=proc.stdout.readline().decode().split()[0]
                def api(tool,data):
                    with urlopen(Request(url+'/'+tool+'/api',json.dumps(data).encode(),headers={'Origin':url,'Content-Type':'application/json'}),timeout=20) as response:result=json.load(response)
                    self.assertNotIn('error',result);return result
                background=next(m for m in api('settings',dict(action='modules'))['modules'] if m['id']=='background')
                self.assertTrue(background['web_enabled']);self.assertTrue(background['availability']['available'])
                model=next(d for d in background['availability']['dependencies'] if d['kind']=='model')
                self.assertTrue(model['optional']);self.assertFalse(model['available'])
                source_info=api('background',dict(action='source',path=str(source)))
                self.assertEqual(source_info['colour'],'#ffffff')
                payload=dict(path=str(source),method='colour',scope='global',colour='#ffffff',tolerance=0,feather=0)
                preview=api('background',dict(payload,action='preview'))
                self.assertEqual(preview['dimensions'],'9x5')
                folders=api('settings',dict(action='load'))['folders'];folders['background']=str(output)
                api('settings',dict(action='save',folders=folders))
                results=[]
                for _ in range(2):
                    job=api('background',dict(payload,action='enqueue'))['job']
                    for _ in range(150):
                        row=next(j for j in api('queue',dict(action='list'))['jobs'] if j['id']==job)
                        if row['status'] in ('completed','failed'):break
                        time.sleep(.03)
                    self.assertEqual(row['status'],'completed',row)
                    path=Path(row['result']['output']);results.append(path)
                    self.assertEqual(path.parent,output);self.assertEqual(pixels(path)[0][3],0)
                self.assertNotEqual(results[0],results[1]);self.assertEqual(hashlib.sha256(source.read_bytes()).digest(),original)
                api('settings',dict(action='modules',id='background',enabled=False))
                with self.assertRaises(HTTPError) as error:
                    api('background',dict(payload,action='enqueue'))
                with error.exception as response:
                    self.assertEqual(response.code,403);self.assertEqual(json.load(response)['code'],'module_disabled')
            finally:
                proc.terminate();proc.wait(timeout=20);proc.stdout.close()
