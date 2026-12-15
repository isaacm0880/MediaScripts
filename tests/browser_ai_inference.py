"""Opt-in real CPU browser workflows; prepared isolated weights, no downloads."""
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import tempfile
from urllib.request import Request,urlopen
from playwright.sync_api import sync_playwright,expect

if os.getenv('MEDIA_TEST_AI_INFERENCE')!='1':raise SystemExit('Set MEDIA_TEST_AI_INFERENCE=1 with the prepared isolated state/runtime/speech fixtures')
with tempfile.TemporaryDirectory() as tmp,sync_playwright() as pw:
 root=Path(tmp);state=root/'state/media-tools/ai';state.mkdir(parents=True)
 fixture=Path(os.environ['MEDIA_TEST_AI_STATE']);records=json.loads((fixture/'registry.json').read_text())
 for value in records.values():value['owned']=False
 (state/'registry.json').write_text(json.dumps(records));shutil.copyfile(fixture/'settings.json',state/'settings.json')
 source=root/'source.mp4';speech=root/'speech.wav'
 sp.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=s=64x48:r=4:d=0.5','-f','lavfi','-i','sine=d=0.5','-c:v','libx264','-c:a','aac',str(source)],check=True)
 sp.run(['ffmpeg','-v','error','-i',os.environ['MEDIA_TEST_AI_SPEECH'],'-t','3',str(speech)],check=True)
 env=dict(os.environ,XDG_STATE_HOME=str(root/'state'),XDG_CONFIG_HOME=str(root/'config'),XDG_DATA_HOME=os.environ['MEDIA_TEST_AI_RUNTIME_HOME'],BROWSER='true',VK_DRIVER_FILES=str(root/'no-gpu-driver.json'))
 proc=sp.Popen(['bash',os.getenv('MEDIA_TEST_DASHBOARD','bin/media-tools-web')],stdout=sp.PIPE,stderr=sp.DEVNULL,env=env);url=proc.stdout.readline().decode().split()[0]
 browser=pw.chromium.launch();page=browser.new_page(viewport=dict(width=1320,height=1000));page.set_default_timeout(20000);errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
 def api(action,tool='ai',**data):
  with urlopen(Request(url+'/'+tool+'/api',json.dumps(dict(action=action,**data)).encode(),headers={'Origin':url,'Content-Type':'application/json'})) as response:result=json.load(response)
  assert 'error' not in result,result
  return result
 def wait(action,previous):
  for _ in range(900):
   jobs=api('list',tool='queue')['jobs'];matched=[j for j in jobs if j['tool']=='ai' and j['data']['action']==action and j['id'] not in previous]
   if matched and matched[0]['status'] in ('completed','failed','cancelled'):assert matched[0]['status']=='completed',matched[0];return matched[0]
   page.wait_for_timeout(100)
  raise AssertionError('AI job timeout '+action)
 def existing():return {j['id'] for j in api('list',tool='queue')['jobs']}
 try:
  page.goto(url+'/#ai');frame=page.frame_locator('#frame-ai');expect(frame.locator('#status')).to_have_text('Ready.');frame.locator('[data-tab=workspace]').click();frame.locator('#path').fill(str(source));frame.locator('#folder').fill(str(root));frame.locator('#load').click();expect(frame.locator('#inspection')).to_contain_text('h264')
  frame.locator('#workflow').select_option('upscale-interpolate');frame.locator('#model').select_option('esrgan-anime-official');before=existing();frame.locator('#previewJob').click();job=wait('workflow',before)
  result=job['result'];output=Path(result['output'])/result['files'][-1];probe=json.loads(sp.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(output)]));assert probe['streams'][0]['width']==128
  frame.locator('#refreshResults').click();expect(frame.locator('#results')).to_contain_text('workflow complete');inner=page.locator('#frame-ai').element_handle().content_frame();inner.wait_for_function('()=>[...document.querySelectorAll("#results video")].some(v=>v.readyState>=1)')
  page.evaluate('sendTo("ai",'+json.dumps(str(output))+')');expect(frame.locator('#workspace')).to_be_visible();expect(frame.locator('#path')).to_have_value(str(output))
  frame.locator('#path').fill(str(speech));frame.locator('#operation').select_option('transcribe');frame.locator('#model').select_option('whisper-ct2-large');before=existing();frame.locator('#run').click();job=wait('transcribe',before);project=job['result']['project']
  frame.locator('#refreshTranscript').click();frame.locator('#transcripts').select_option(project);frame.locator('#loadTranscript').click();expect(frame.locator('#timing')).to_contain_text('token estimates');expect(frame.locator('#words button').first).to_contain_text('And')
  before=existing();frame.locator('#wavePreview').click();wait('caption_preview',before);frame.locator('#loadTranscript').click();expect(frame.locator('#speech')).to_have_attribute('src','/ai/preview/'+project+'.m4a');frame.locator('#words button').first.click()
  frame.locator('#operation').select_option('enhance');before=existing();frame.locator('#run').click();job=wait('enhance',before);frame.locator('#refreshResults').click();expect(frame.locator('#results')).to_contain_text('RNNoise');expect(frame.locator('#results')).to_contain_text('Original · compare')
  before=existing();frame.get_by_role('button',name='Prepare compatible original-audio preview').click();wait('audio_compare',before);frame.locator('#refreshResults').click();expect(frame.locator('#results audio').first).to_have_attribute('src','/ai/preview/'+job['data']['task']+'-original.m4a')
  page.set_viewport_size(dict(width=390,height=844));page.wait_for_timeout(300);inner=page.locator('#frame-ai').element_handle().content_frame();assert inner.evaluate('document.documentElement.scrollWidth<=innerWidth'),'AI narrow overflow';assert not errors,errors
  print('PASS REAL CPU AI browser: saved workflow short preview, native output, AI handoff, cached Whisper word transcription, waveform/seek, RNNoise A/B playback, narrow layout; no downloads/GPU inference.')
 finally:
  browser.close();proc.terminate()
  try:proc.wait(timeout=15)
  except sp.TimeoutExpired:proc.kill();proc.wait()
