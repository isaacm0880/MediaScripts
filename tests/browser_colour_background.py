"""Installed colour-removal workflow at desktop/narrow widths; no AI inference."""

from browser_helpers import choose_tool
import hashlib
import json
import os
from pathlib import Path
import subprocess as sp
import tempfile
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    root=Path(tmp);source=root/'plain.png';folder=root/'exports';folder.mkdir()
    sp.run(['magick','-size','400x200','xc:white','-fill','black','-draw','rectangle 190,0 209,199',
            '-fill','#2030a0','-draw','rectangle 70,70 129,129',
            '(','-size','20x20','xc:none',')','-geometry','+300+80','-compose','Copy','-composite',str(source)],check=True)
    original=hashlib.sha256(source.read_bytes()).digest()
    proc=sp.Popen(['bash',os.getenv('MEDIA_TEST_DASHBOARD',str(ROOT/'bin/media-tools-web'))],stdout=sp.PIPE,stderr=sp.DEVNULL,
                  env=dict(os.environ,HOME=tmp,XDG_CONFIG_HOME=tmp,XDG_STATE_HOME=tmp,BROWSER='true',
                           U2NET_HOME=str(root/'no-model'),MEDIA_AI_PYTHON='/no/optional/ai/python'))
    browser=pw.chromium.launch();page=browser.new_page(viewport=dict(width=1280,height=900))
    page.set_default_timeout(15000);errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
    def preview():
        page.click('#preview');expect(page.locator('#bgPreviewStatus')).to_contain_text('Preview ready')
        page.wait_for_function('document.querySelector("#after").complete&&document.querySelector("#after").naturalWidth>0')
    def pixel(x,y,id='after'):
        return page.locator('#'+id).evaluate('''(image,point)=>{const c=document.createElement('canvas');c.width=image.naturalWidth;c.height=image.naturalHeight;const ctx=c.getContext('2d');ctx.drawImage(image,0,0);return [...ctx.getImageData(point[0],point[1],1,1).data]}''',[x,y])
    def export(number):
        page.click('#run');expect(page.locator('#history strong')).to_have_count(number)
        expect(page.locator('#history strong').first).to_contain_text('completed')
        response=page.request.post(url+'/queue/api',data=dict(action='list'),headers={'Origin':url})
        job=response.json()['jobs'][0];assert job['tool']=='background' and job['data']['method']=='colour'
        path=Path(job['result']['output']);assert path.parent==folder and path.suffix=='.png'
        return path
    try:
        url=proc.stdout.readline().decode().split()[0];page.goto(url+'/#background')
        settings=page.request.post(url+'/settings/api',data=dict(action='load'),headers={'Origin':url}).json()['folders']
        settings['background']=str(folder)
        assert page.request.post(url+'/settings/api',data=dict(action='save',folders=settings),headers={'Origin':url}).ok
        expect(page.locator('#bgMethod')).to_have_value('colour')
        expect(page.locator('#bgModeHelp')).to_contain_text('plain backgrounds')
        page.fill('#path',str(source));page.click('#bgLoad')
        expect(page.locator('#pair')).to_be_visible();expect(page.locator('#bgColour')).to_have_value('#ffffff')
        page.wait_for_function('document.querySelector("#before").complete&&document.querySelector("#before").naturalWidth>0')
        box=page.locator('#before').bounding_box()
        page.locator('#before').click(position=dict(x=box['width']*.1,y=box['height']*.15))
        expect(page.locator('#message')).to_contain_text('Selected #ffffff')
        page.fill('#bgTolerance','0');preview()
        assert pixel(20,20)[3]==0 and pixel(360,20)[3]==255 and pixel(100,100)[3]==255
        assert pixel(310,90)[3]==0 and pixel(20,20,'before')[3]==255
        first=export(1);first_bytes=first.read_bytes()

        choose_tool(page, 'background');page.select_option('#bgMethod','ai')
        expect(page.locator('#colourControls')).to_be_hidden()
        expect(page.locator('#bgModeHelp')).to_contain_text('U²-Net')
        assert page.evaluate("options('background').method")=='ai'
        page.click('#preview')
        expect(page.locator('#message')).to_contain_text('U²-Net missing')
        page.select_option('#bgMethod','colour')
        # Manual entry removes the chosen subject colour, rather than always assuming white.
        page.fill('#bgColour','#2030a0');page.select_option('#bgScope','global');preview()
        assert pixel(100,100)[3]==0 and pixel(20,20)[3]==255
        page.click('#bgReset')
        expect(page.locator('#bgTolerance')).to_have_value('10');expect(page.locator('#bgFeather')).to_have_value('0')
        expect(page.locator('#bgColour')).to_have_value('#ffffff');expect(page.locator('#bgScope')).to_have_value('contiguous')
        page.wait_for_function('document.querySelector("#after").complete&&document.querySelector("#after").naturalWidth>0')
        assert pixel(100,100)[3]==255

        page.set_viewport_size(dict(width=375,height=850))
        page.select_option('#bgScope','global');page.fill('#bgTolerance','0');page.fill('#bgFeather','1.5');preview()
        assert pixel(20,20)[3]==0 and pixel(360,20)[3]==0 and pixel(310,90)[3]==0
        assert 0<pixel(69,100)[3]<255 and 0<pixel(70,100)[3]<255
        page.select_option('#bgZoom','2')
        assert page.locator('#before').evaluate('(image)=>image.parentElement.parentElement.scrollWidth>image.parentElement.parentElement.clientWidth')
        assert 'repeating-conic-gradient' in page.locator('#after').evaluate('(image)=>getComputedStyle(image.parentElement.parentElement).backgroundImage')
        page.locator('#before').evaluate('(image)=>image.parentElement.parentElement.scrollLeft=80')
        assert not page.evaluate('document.documentElement.scrollWidth>innerWidth')
        second=export(2);assert second!=first and first.read_bytes()==first_bytes
        assert hashlib.sha256(source.read_bytes()).digest()==original
        dims=sp.check_output(['magick','identify','-format','%wx%h',str(second)])
        assert dims==b'400x200'
        page.goto(url+'/#settings/modules');page.uncheck('#module-background')
        expect(page.locator('#module-state-background')).to_contain_text('Disabled for web')
        page.goto(url+'/#background');expect(page.locator('#disabledTool')).to_be_visible()
        page.locator('#disabledTool a').click();page.check('#module-background')
        expect(page.locator('#module-state-background')).to_contain_text('Enabled for web')
        choose_tool(page, 'background');expect(page.locator('#bgMethod')).to_have_value('colour')
        # Shared comparison wrappers still display Image Converter previews correctly.
        choose_tool(page, 'image');page.fill('#path',str(source));page.click('#preview')
        expect(page.locator('#pair')).to_be_visible();expect(page.locator('#message')).to_contain_text('400x200')
        assert not page.evaluate('document.documentElement.scrollWidth>innerWidth')
        assert not errors,errors
        print('Colour picking/manual entry, tolerance, connected/global masks, feathering, alpha, zoom/reset, PNG queue/folders, module controls and existing AI selection passed at 1280px/375px. No AI inference.',flush=True)
    finally:
        browser.close();proc.terminate();proc.wait(timeout=20);proc.stdout.close()
