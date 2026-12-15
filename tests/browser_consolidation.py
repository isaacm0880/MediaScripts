"""Focused installed/source UI checks with synthetic files and a fake KDE D-Bus endpoint.

Does not start real Discord activity or change the desktop's appmenu module.
"""

from browser_helpers import choose_tool
import json
import os
from pathlib import Path
import subprocess as sp
import tempfile

from playwright.sync_api import sync_playwright, expect

with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    root = Path(tmp)
    state = root / 'kde-state'
    state.write_text('appmenu')
    fake = root / 'qdbus6'
    fake.write_text('''#!/usr/bin/env python3
import os, pathlib, sys
p=pathlib.Path(os.environ['TEST_KDE_STATE'])
method=sys.argv[-1] if sys.argv[-1]!='appmenu' else sys.argv[-2]
if method.endswith('loadedModules'): print(p.read_text())
elif p.with_suffix('.fail').exists(): print('false')
elif method.endswith('unloadModule'): p.write_text(''); print('true')
elif method.endswith('loadModule'): p.write_text('appmenu'); print('true')
else: sys.exit(1)
''')
    fake.chmod(0o755)
    image, clip = root/'image.jpg', root/'clip.mp4'
    sp.run(['magick','-size','160x100','gradient:blue-white',str(image)],check=True)
    sp.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=s=160x120:d=1',
            '-f','lavfi','-i','sine=d=1','-i',str(image),'-map','0','-map','1','-map','2',
            '-c:v:1','copy','-disposition:v:1','attached_pic',str(clip)],check=True)
    proc = sp.Popen(['bash',os.getenv('MEDIA_TEST_DASHBOARD','bin/media-tools-web')],
                    stdout=sp.PIPE,stderr=sp.DEVNULL,
                    env=dict(os.environ, BROWSER='true', HOME=tmp,XDG_STATE_HOME=tmp,
                             XDG_CONFIG_HOME=tmp,TEST_KDE_STATE=str(state),PATH=tmp+':'+os.environ['PATH']))
    browser = pw.chromium.launch()
    page = browser.new_page()
    page.set_default_timeout(15000)
    errors=[]
    page.on('pageerror',lambda error: errors.append(str(error)))
    try:
        url=proc.stdout.readline().decode().split()[0]
        page.goto(url+'/#png')
        expect(page.locator('#nav')).to_have_value('image')
        expect(page.locator('#imageFormat')).to_have_value('png')
        expect(page.locator('#pngNative')).to_be_checked()
        for retired in ('png','resolve','square','keyboard'):
            assert not page.locator(f'#nav option[value="{retired}"]').count()
        page.fill('#path',str(image))
        page.fill('#width','80')
        page.click('#preview')
        expect(page.locator('#pair')).to_be_visible()
        expect(page.locator('#message')).to_contain_text('80x50')
        page.click('#run')
        expect(page.locator('#history strong').first).to_contain_text('completed')
        converted=list(root.glob('image-converted*.png'))
        assert len(converted)==1
        assert sp.check_output(['magick','identify','-format','%wx%h',str(converted[0])])==b'80x50'

        page.goto(url+'/#square')
        expect(page.locator('#nav')).to_have_value('cover')
        expect(page.locator('#coverCrop')).to_be_checked()
        page.fill('#path',str(clip))
        page.click('#preview')
        expect(page.locator('#pair')).to_be_visible()
        expect(page.locator('#message')).to_contain_text('100x100')
        page.uncheck('#coverCrop')
        expect(page.locator('#pair')).to_be_hidden()
        page.click('#preview')
        expect(page.locator('#message')).to_contain_text('160x100')
        page.click('#run')
        expect(page.locator('#history strong').first).to_contain_text('completed')
        expect(page.locator('#history strong')).to_have_count(2)
        expect(page.locator('#history strong').first).to_contain_text('completed')
        assert (root/'clip-cover.png').is_file()
        page.goto(url+'/#square')
        page.fill('#path',str(clip))
        page.click('#run')
        expect(page.locator('#history strong').first).to_contain_text('completed')
        expect(page.locator('#history strong')).to_have_count(3)
        expect(page.locator('#history strong').first).to_contain_text('completed')
        assert (root/'clip-thumbnail.jpg').is_file()

        page.goto(url+'/#convert')
        frame=page.frame_locator('#frame-convert')
        expect(frame.locator('#preset')).to_have_value('general')
        frame.locator('#path').fill(str(clip));frame.locator('#load').click()
        expect(frame.locator('#msg')).to_contain_text('Ready.')
        frame.locator('#preset').select_option('resolve')
        expect(frame.locator('#resolveVideo')).to_be_visible()
        expect(frame.locator('#workflow')).to_be_visible()
        expect(frame.locator('#msg')).to_contain_text('Ready.')
        frame.locator('#audio').select_option('pcm_s24le')
        frame.locator('#start').click()
        expect(frame.locator('#msg')).to_contain_text('Saved ',timeout=30000)
        output=list(root.glob('clip - Resolve*.mov'))
        assert len(output)==1
        sp.run(['ffmpeg','-v','error','-i',str(output[0]),'-f','null','-'],check=True)
        frame.locator('#preset').select_option('general')
        expect(frame.locator('#standard')).to_be_visible()
        expect(frame.locator('#resolveVideo')).to_be_hidden()
        page.goto(url+'/#resolve')
        expect(page.locator('#nav')).to_have_value('convert')
        frame=page.frame_locator('#frame-convert')
        expect(frame.locator('#preset')).to_have_value('resolve')

        page.goto(url+'/#keyboard')
        expect(page.locator('#nav')).to_have_value('presence')
        expect(page.locator('#keyboardToggle')).to_be_enabled()
        expect(page.locator('#keyboardToggle')).not_to_be_checked()
        page.check('#keyboardToggle')
        expect(page.locator('#keyboardStatus')).to_contain_text('enabled')
        assert state.read_text()==''
        # Poll must reflect a state change made outside the dashboard.
        state.write_text('appmenu')
        expect(page.locator('#keyboardToggle')).not_to_be_checked(timeout=6000)
        state.with_suffix('.fail').touch()
        page.check('#keyboardToggle')
        expect(page.locator('#keyboardError')).to_contain_text('declined')
        expect(page.locator('#keyboardToggle')).not_to_be_checked()
        page.fill('#app','123456789')
        page.fill('#key','test-cover')
        page.click('#save')
        expect(page.locator('#message')).to_contain_text('Saved')
        page.reload()
        expect(page.locator('#app')).to_have_value('123456789')
        expect(page.locator('#key')).to_have_value('test-cover')
        page.fill('#app','invalid')
        page.check('#presenceToggle')
        expect(page.locator('#presenceError')).not_to_have_text('')
        expect(page.locator('#presenceToggle')).not_to_be_checked()
        saved=json.loads((root/'resolve-discord-presence/portable.json').read_text())
        assert saved['app_id']=='123456789'
        for width in (1280,375):
            page.set_viewport_size(dict(width=width,height=850))
            for tool in ('image','cover','presence','convert'):
                choose_tool(page, tool)
                page.wait_for_timeout(100)
                assert not page.evaluate('document.documentElement.scrollWidth>innerWidth'),(width,tool)
                if tool=='convert':
                    frame=page.frame_locator('#frame-convert')
                    for preset in ('general','resolve'):
                        frame.locator('#preset').select_option(preset)
                        assert not frame.locator('html').evaluate('(el)=>el.scrollWidth>innerWidth')
        assert not errors,errors
        print('Four consolidated workflows, compatibility links, synthetic exports, desktop state/error fixtures and responsive layouts passed.')
    finally:
        browser.close()
        proc.terminate();proc.wait(timeout=20);proc.stdout.close()
