"""Current-preview crop suggestions in standalone Framecut and the dashboard."""
import hashlib
import json
import os
from pathlib import Path
import subprocess as sp
import tempfile
from playwright.sync_api import sync_playwright, expect

with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    root=Path(tmp);source=root/'borders.mkv'
    sp.run(['ffmpeg','-v','error','-f','lavfi','-i',
            'color=white:s=280x160:r=10:d=1,pad=320:240:20:40:black',
            '-f','lavfi','-i','color=white:s=240x200:r=10:d=1,pad=320:240:40:20:black',
            '-filter_complex','[0:v][1:v]concat=n=2:v=1:a=0[v]',
            '-map','[v]','-c:v','ffv1',str(source)],check=True)
    original=hashlib.sha256(source.read_bytes()).digest()
    browser=pw.chromium.launch()
    for launcher,embedded in [(os.getenv('MEDIA_TEST_FRAMECUT','bin/framecut'),False),
                              (os.getenv('MEDIA_TEST_DASHBOARD','bin/media-tools-web'),True)]:
        proc=sp.Popen(['bash',launcher],stdout=sp.PIPE,stderr=sp.DEVNULL,
                      env=dict(os.environ,BROWSER='true',XDG_CONFIG_HOME=str(root/'config'),XDG_STATE_HOME=str(root/'state')))
        try:
            url=proc.stdout.readline().decode().split()[0]
            page=browser.new_page(viewport=dict(width=1280,height=1000))
            page.set_default_timeout(20000)
            errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto(url+('/#crop' if embedded else '/'))
            frame=page.frame_locator('#frame-crop') if embedded else page
            expect(frame.locator('#analyseFrame')).to_be_disabled()
            frame.locator('#path').fill(str(source));frame.locator('#analyse').click()
            expect(frame.locator('#analyseFrame')).to_be_enabled()
            # Default preview is at 35%, before the border change.
            frame.locator('#analyseFrame').click()
            expect(frame.locator('#status')).to_have_text('FRAME ONLY')
            expect(frame.locator('#l')).to_have_value('20')
            expect(frame.locator('#t')).to_have_value('40')
            # A slider value that has not loaded a frame must not change analysis time.
            frame.locator('#seek').evaluate('el=>el.value=70')
            frame.locator('#analyseFrame').click()
            expect(frame.locator('#msg')).to_contain_text('suggestion at 0.7 s')
            expect(frame.locator('#l')).to_have_value('20')
            frame.locator('#seek').dispatch_event('change')
            expect(frame.locator('#pos')).to_have_text('1.4 s')
            expect(frame.locator('#analyseFrame')).to_be_enabled()
            frame.locator('#mode').click()
            frame.locator('#analyseFrame').click()
            expect(frame.locator('#msg')).to_contain_text('suggestion at 1.4 s')
            expect(frame.locator('#l')).to_have_value('40')
            expect(frame.locator('#t')).to_have_value('20')
            expect(frame.locator('#mode')).to_have_text('Show cropped')
            frame.locator('#l').fill('42')
            expect(frame.locator('#ratio')).to_have_value('custom')
            def fail_analysis(route):
                if route.request.post_data_json.get('action')=='analyse_frame':
                    route.fulfill(json=dict(error='No usable border suggestion at this frame.'))
                else:route.continue_()
            page.route('**/api',fail_analysis)
            frame.locator('#analyseFrame').click()
            expect(frame.locator('#msg')).to_contain_text('No usable border')
            expect(frame.locator('#l')).to_have_value('42')
            expect(frame.locator('#t')).to_have_value('20')
            expect(frame.locator('#ratio')).to_have_value('custom')
            for width in [1280,375]:
                page.set_viewport_size(dict(width=width,height=900))
                assert not frame.locator('html').evaluate('el=>el.scrollWidth>innerWidth')
                expect(frame.locator('#analyseFrame')).to_be_visible()
            frame.locator('#path').fill('')
            expect(frame.locator('#analyseFrame')).to_be_disabled()
            assert not errors,errors
            page.close()
        finally:proc.terminate();proc.wait(timeout=10);proc.stdout.close()
    browser.close()
    assert hashlib.sha256(source.read_bytes()).digest()==original
    assert sorted(p.name for p in root.glob('*.mkv'))==['borders.mkv']
    print('Framecut current-frame analysis, exact preview selection, editable margins, failure preservation and mobile layouts passed in standalone/dashboard.')
