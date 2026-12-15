"""AI workspace browser using an imported disposable transcript; no real inference claim."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile
from urllib.request import Request,urlopen
from playwright.sync_api import sync_playwright,expect

sys.path[:0]=[str(Path(__file__).resolve().parents[1]/'lib/dashboard'),str(Path(__file__).resolve().parents[1]/'lib')]
import ai_captions

with tempfile.TemporaryDirectory() as tmp,sync_playwright() as pw:
 root=Path(tmp);source=root/'speech.mp4';sp.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=s=160x90:r=12:d=2','-f','lavfi','-i','sine=d=2','-c:v','libx264','-c:a','aac',str(source)],check=True)
 env=dict(os.environ,XDG_STATE_HOME=tmp,XDG_CONFIG_HOME=tmp,XDG_DATA_HOME=str(root/'data'),BROWSER='true')
 original=os.environ.copy();os.environ.update(env)
 try:doc=ai_captions.create(source,[dict(text='你好',start=.1,end=.4),dict(text='café!',start=.5,end=1)])
 finally:os.environ.clear();os.environ.update(original)
 proc=sp.Popen(['bash',os.getenv('MEDIA_TEST_DASHBOARD','bin/media-tools-web')],stdout=sp.PIPE,stderr=sp.DEVNULL,env=env);url=proc.stdout.readline().decode().split()[0]
 browser=pw.chromium.launch();page=browser.new_page(viewport=dict(width=1300,height=1000));page.set_default_timeout(15000);errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
 def api(action,**data):
  with urlopen(Request(url+'/ai/api',json.dumps(dict(action=action,**data)).encode(),headers={'Origin':url,'Content-Type':'application/json'})) as response:value=json.load(response)
  assert 'error' not in value,value
  return value
 try:
  page.goto(url+'/#ai');frame=page.frame_locator('#frame-ai');expect(frame.locator('#status')).to_have_text('Ready.');expect(frame.locator('#modelCards .panel')).to_have_count(len(api('models')['models']))
  frame.locator('[data-tab=settings]').click();frame.locator('#pref-threads').fill('2');frame.locator('#save').click();expect(frame.locator('#status')).to_have_text('Ready.');assert api('settings')['threads']==2
  frame.locator('[data-tab=workspace]').click();frame.locator('#path').fill(str(source));frame.locator('#load').click();expect(frame.locator('#inspection')).to_contain_text('h264')
  frame.locator('#loadTranscript').click();expect(frame.locator('#words input[type=text]').first).to_have_value('你好');frame.locator('#words input[type=text]').first.fill('你好 world');frame.locator('#saveTranscript').click();expect(frame.locator('#status')).to_have_text('Ready.');assert api('transcript',id=doc['id'])['words'][0]['text']=='你好 world'
  frame.locator('#undo').click();expect(frame.locator('#words input[type=text]').first).to_have_value('你好');frame.locator('#redo').click();expect(frame.locator('#words input[type=text]').first).to_have_value('你好 world')
  frame.locator('#wavePreview').click();page.wait_for_timeout(1000)
  for _ in range(50):
   result=page.request.get(url+'/ai/preview/'+doc['id']+'.json')
   if result.ok:break
   page.wait_for_timeout(100)
  assert result.ok
  frame.locator('#loadTranscript').click();expect(frame.locator('#speech')).to_have_attribute('src','/ai/preview/'+doc['id']+'.m4a')
  frame.locator('#folder').fill(str(root));frame.locator('#exportCaptions').click();page.wait_for_timeout(1000);frame.locator('#refreshResults').click();expect(frame.locator('#results')).to_contain_text('captions.srt')
  page.set_viewport_size(dict(width=390,height=844));page.wait_for_timeout(200);inner=page.locator('#frame-ai').element_handle().content_frame();assert inner.evaluate('document.documentElement.scrollWidth<=innerWidth'),'AI narrow overflow';assert not errors,errors
  assert not list((root/'media-tools/ai/models').glob('**/*.bin')),'Unexpected weight download'
  print('PASS AI browser: model catalogue/settings, inspect, transcript editing/undo/redo, waveform, real subtitle export, narrow layout; no inference weights downloaded.')
 finally:
  browser.close();proc.terminate()
  try:proc.wait(timeout=15)
  except sp.TimeoutExpired:proc.kill();proc.wait()
