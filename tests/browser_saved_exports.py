"""Save a real completed encode elsewhere after a destination permission failure."""
import hashlib
import json
import os
from pathlib import Path
import subprocess as sp
import tempfile
import time
from playwright.sync_api import sync_playwright, expect

with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    root=Path(tmp);bad=root/'initial-output';bad.mkdir();good=root/'new-output';good.mkdir()
    source=root/'source.mp4'
    sp.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=s=640x360:r=24:d=3',
            '-c:v','libx264','-preset','ultrafast',str(source)],check=True)
    original=hashlib.sha256(source.read_bytes()).hexdigest()
    proc=sp.Popen(['bash',os.getenv('MEDIA_TEST_DASHBOARD','bin/media-tools-web')],stdout=sp.PIPE,stderr=sp.DEVNULL,
                  env=dict(os.environ,BROWSER='true',XDG_CONFIG_HOME=tmp,XDG_STATE_HOME=tmp,HOME=tmp))
    browser=pw.chromium.launch();page=browser.new_page(viewport=dict(width=1280,height=1000))
    page.set_default_timeout(20000);errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    try:
        url=proc.stdout.readline().decode().split()[0]
        def api(tool,**values):
            response=page.request.post(url+'/'+tool+'/api',data=values,headers={'Origin':url})
            result=response.json();assert 'error' not in result,result
            return result
        folders=api('settings',action='load')['folders'];folders['convert']=str(bad)
        api('settings',action='save',folders=folders)
        key=api('convert',action='convert',path=str(source),profile='webm',quality='normal',track='all')['job']
        for _ in range(400):
            if list(bad.glob('.media-tools-*')):break
            time.sleep(.005)
        else:raise AssertionError('Encoder workspace did not appear')
        bad.chmod(0o500)
        for _ in range(600):
            job=api('queue',action='list')['jobs'][0]
            if job['status']=='failed':break
            time.sleep(.02)
        else:raise AssertionError(job)
        assert job['prepared'],job
        receipt=job['prepared'];saved=Path(receipt['output']);assert saved.is_file()
        bad.chmod(0o700)
        page.goto(url+'/#queue')
        expect(page.get_by_role('button',name='Save encoded file',exact=True)).to_be_visible()
        page.get_by_role('button',name='Clear finished history',exact=True).click()
        expect(page.get_by_role('button',name='Save encoded file',exact=True)).to_be_visible()
        page.reload()
        for width in [1280,375]:
            page.set_viewport_size(dict(width=width,height=900))
            expect(page.get_by_role('textbox',name='Save encoded file folder')).to_be_visible()
            assert not page.evaluate('document.documentElement.scrollWidth>innerWidth')
        page.get_by_role('textbox',name='Save encoded file folder').fill(str(good))
        page.get_by_role('button',name='Save encoded file',exact=True).click()
        expect(page.locator('#history strong').first).to_contain_text('completed')
        records=api('queue',action='list')['jobs'];assert len(records)==1 and records[0]['id']==key
        output=Path(records[0]['result']['output']);assert output.parent==good
        assert hashlib.sha256(output.read_bytes()).hexdigest()==receipt['sha256']
        assert hashlib.sha256(source.read_bytes()).hexdigest()==original
        sp.run(['ffmpeg','-v','error','-i',str(output),'-f','null','-'],check=True)
        assert not errors,errors
        print('Real encode retained after permission failure, clear/reload preservation and save-only destination change passed at desktop/narrow widths.')
    finally:
        bad.chmod(0o700);browser.close();proc.terminate();proc.wait(timeout=10);proc.stdout.close()
