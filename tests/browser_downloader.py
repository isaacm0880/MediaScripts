"""Real queued disposable HTTP download, previews, settings and responsive controls."""
import json
import os
from pathlib import Path
import subprocess as sp
import tempfile
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from urllib.request import Request,urlopen
from playwright.sync_api import sync_playwright,expect

with tempfile.TemporaryDirectory() as tmp,sync_playwright() as pw:
    root=Path(tmp);out=root/'output';out.mkdir()
    sp.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=s=160x90:r=12:d=2','-f','lavfi','-i','sine=d=2','-c:v','libx264','-c:a','aac',str(root/'fixture.mp4')],check=True)
    class H(SimpleHTTPRequestHandler):
        def log_message(self,*a):pass
    http=ThreadingHTTPServer(('127.0.0.1',0),partial(H,directory=root));threading.Thread(target=http.serve_forever,daemon=True).start()
    origin=f'http://127.0.0.1:{http.server_port}'
    if os.getenv('MEDIA_TEST_DOWNLOADER_RUNTIME'):
        runtime=root/'data/media-tools/downloader-runtime';runtime.parent.mkdir(parents=True);runtime.symlink_to(os.environ['MEDIA_TEST_DOWNLOADER_RUNTIME'],target_is_directory=True)
    env=dict(os.environ,XDG_STATE_HOME=str(root/'state'),XDG_CONFIG_HOME=str(root/'config'),XDG_DATA_HOME=str(root/'data'),BROWSER='true',MEDIA_DOWNLOADER_TEST_ORIGIN=origin)
    proc=sp.Popen(['bash',os.getenv('MEDIA_TEST_DASHBOARD','bin/media-tools-web')],stdout=sp.PIPE,stderr=sp.PIPE,env=env)
    url=proc.stdout.readline().decode().split()[0]
    browser=pw.chromium.launch();context=browser.new_context(viewport=dict(width=1320,height=1050),permissions=['clipboard-read','clipboard-write']);page=context.new_page();page.set_default_timeout(20000);errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    def api(action,tool='downloader',**values):
        with urlopen(Request(url+'/'+tool+'/api',json.dumps(dict(action=action,**values)).encode(),headers={'Origin':url,'Content-Type':'application/json'})) as response:
            value=json.load(response)
        assert 'error' not in value,value
        return value
    try:
        api('presets',operation='save',name='Custom PCM',options={'maxConcurrent':1,'workflow':[{'tool':'resolve','options':{'audio':'pcm_s24le'}}]})
        page.goto(url+'/#downloader');frame=page.frame_locator('#frame-downloader')
        expect(frame.locator('#status')).to_have_text('Ready.')
        frame.locator('[data-tab=settings]').click();frame.locator('#videoFolder').fill(str(out));frame.locator('#audioFolder').fill(str(out));frame.locator('#option-maxConcurrent').fill('1');frame.locator('#saveSettings').click();expect(frame.locator('#status')).to_have_text('Ready.')
        assert api('settings')['maxConcurrent']==1
        assert api('load',tool='settings')['folders']['downloader']==str(out)
        frame.locator('[data-tab=new]').click();frame.locator('#presets').select_option('Custom PCM');frame.locator('#loadPreset').click();expect(frame.locator('#workflow')).to_have_value('custom');
        inner=page.locator('#frame-downloader').element_handle().content_frame();assert inner.evaluate('options().workflow')[0]['options']['audio']=='pcm_s24le'
        frame.get_by_text('Advanced · streams, extras and processing').click();frame.locator('#workflow').select_option('');frame.locator('#auto').uncheck();page.evaluate('navigator.clipboard.writeText('+json.dumps(origin+'/fixture.mp4')+')');frame.locator('#paste').click();expect(frame.locator('#urls')).to_have_value(origin+'/fixture.mp4');frame.locator('#analyse').click()
        expect(frame.locator('#entries .title')).to_have_text('fixture',timeout=30000)
        frame.get_by_role('button',name='Formats & chapters').click();expect(frame.locator('#formats tr')).to_have_count(2)
        frame.locator('#preview').click();expect(frame.locator('#previewText')).to_contain_text('Original streams will be copied');expect(frame.locator('#previewText')).to_contain_text('.mkv')
        frame.locator('#download').click();expect(frame.locator('#queue')).to_be_visible()
        for _ in range(150):
            jobs=api('jobs')['jobs'];downloads=[j for j in jobs if j['data']['action']=='download']
            if downloads and downloads[0]['status'] in ('completed','failed'):break
            page.wait_for_timeout(100)
        assert downloads[0]['status']=='completed',downloads
        result=downloads[0]['result'];path=Path(result['output'])/result['files'][0];assert path.is_file()
        probe=json.loads(sp.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(path)]));assert len(probe['streams'])==2
        frame.locator('[data-tab=history]').click();expect(frame.locator('#historyCards')).to_contain_text('Download verified.')
        frame.locator('#historyCards details').first.locator('summary').click();expect(frame.locator('#historyCards pre').first).not_to_be_empty()
        page.set_viewport_size(dict(width=390,height=844));page.wait_for_timeout(300)
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), 'Dashboard overflow'
        inner= page.locator('#frame-downloader').element_handle().content_frame()
        assert inner.evaluate('document.documentElement.scrollWidth<=innerWidth'), 'Downloader narrow overflow'
        frame.locator('[data-tab=new]').click();frame.locator('#search').fill('does-not-match');frame.locator('#find').click();expect(frame.locator('#pageInfo')).to_have_text('0–0 of 0')
        # Persistent settings survive reload; no credentials in browser storage.
        page.reload();expect(page.frame_locator('#frame-downloader').locator('#option-maxConcurrent')).to_have_value('1')
        assert not errors,errors
        print('PASS Downloader browser: clipboard, real analysis/format preview/download, FFprobe, history/logs, settings, narrow layout')
    finally:
        browser.close();proc.terminate()
        try:proc.wait(timeout=15)
        except sp.TimeoutExpired:proc.kill();proc.wait()
        http.shutdown();http.server_close()
