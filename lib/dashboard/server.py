"""One loopback listener for the MediaScripts dashboard and its tools."""
import html
import importlib.util
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess as sp
import sys
import tempfile
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = Path(__file__).resolve().parent
LIB = HERE.parent
sys.path.insert(0, str(LIB / 'frameconvert'))
sys.path.insert(0, str(LIB))
sys.path.insert(0, str(HERE))
from jobs import Jobs, web_submission_guard
from tool_registry import REGISTRY
import system_info
import audio
import studio
import music
import music_providers
import images
import scenepack
import video_tools
import downloader
import ai_tools
from media_settings import folders_file, web_registry, require_web_module, set_module_enabled, WebModuleDisabled
from media_settings import check_folder, cli_settings, presence_defaults, save_settings, destination, load_folders, save_folders

MEDIA = tuple(m['id'] for m in REGISTRY.modules if m.get('transport')=='media')
VIDEO = tuple(m['id'] for m in REGISTRY.modules if m.get('transport')=='video')
TOOLS = REGISTRY.ids(route=True)
locks = {name: threading.Lock() for name in TOOLS}
presence = None
presence_log = None


def load(name, source):
    # Isolate each tool's temporary files, job locks and progress.
    spec = importlib.util.spec_from_file_location(name, LIB / source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.resolve_mode = name == 'resolve'
    return module


apps = {name: load(name, 'frameconvert/convert.py')
        for name in ('convert', 'resolve', *MEDIA)}
apps['crop'] = load('crop', 'framecut/local-ui.py')


def run(*args):
    result = sp.run(args, stdin=sp.DEVNULL, capture_output=True, text=True, errors='replace')
    if result.returncode:
        raise ValueError(result.stderr[-800:] or 'Operation failed.')
    return result.stdout.strip()


def artwork(src, target, square):
    streams = json.loads(run('ffprobe', '-v', 'error', '-select_streams', 'v',
                             '-show_entries', 'stream=index:stream_disposition=attached_pic',
                             '-of', 'json', str(src)))['streams']
    art = next((s for s in streams if s.get('disposition', {}).get('attached_pic')), None)
    if not art:
        raise ValueError('No embedded cover found.')
    options = ['-vf', 'crop=min(iw\\,ih):min(iw\\,ih)', '-q:v', '2'] if square else []
    run('ffmpeg', '-nostdin', '-v', 'error', '-i', str(src), '-map',
        '0:' + str(art['index']), '-frames:v', '1', *options, str(target))


def export(name, data, work=None):
    app = apps[name]
    src = Path(data['path']).expanduser().resolve(strict=True)
    if not src.is_file():
        raise ValueError('Select a file.')
    configured = cli_settings('image-to-png')['OUT_DIR'] if name == 'png' else ''
    folder = work or destination(name, src, configured,
                         str(src) in uploads, data.get('choose'))
    if folder is None:
        pick = app.dialog('--getexistingdirectory', app.downloads if app.downloads.exists() else Path.home())
        if not pick:
            return {'message': 'Cancelled.'}
        folder = Path(pick).resolve(strict=True)
        if app.stage and folder.is_relative_to(Path(app.stage.name).resolve()):
            raise ValueError('Select a permanent folder.')
    if name == 'png':
        output = run('bash', str(LIB.parent/'bin/image-to-png'), '--out-dir', str(folder), '--', str(src))
        for line in output.splitlines():
            if '  ->  ' in line:
                return {'message':'Saved '+line.split('  ->  ', 1)[1]}
        return {'message':output[-500:]}
    suffix = {'trim': '-cropped.png', 'png': '.png', 'cover': '-cover.png',
              'square': '-thumbnail.jpg'}[name]
    with tempfile.TemporaryDirectory(dir=folder, prefix='.media-tools-') as tmp:
        target = Path(tmp) / ('result' + suffix)
        if name in ('cover', 'square'):
            artwork(src, target, name == 'square')
        else:
            args = []
            if name == 'trim':
                tolerance = int(data['tolerance'])
                if not 0 <= tolerance <= 30:
                    raise ValueError('Choose a tolerance from 0 to 30%.')
                args = ['-fuzz', str(tolerance)+'%', '-trim', '+repage']
            run('magick', str(src)+'[0]', *args, str(target))
            if name == 'trim' and run('magick','identify','-format','%wx%h',str(target)) == run(
                    'magick','identify','-format','%wx%h',str(src)+'[0]'):
                return {'message': 'No border detected. No file written.'}
        if not target.is_file() or not target.stat().st_size:
            raise ValueError('No image was produced.')
        for i in range(10000):
            dest = folder / (src.stem + (f' ({i})' if i else '') + suffix)
            try:
                fd = os.open(dest, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            except FileExistsError:
                continue
            os.close(fd)
            try:
                os.replace(target, dest)
            except OSError:
                dest.unlink(missing_ok=True)
                raise
            return {'message': 'Saved ' + str(dest)}
        raise ValueError('No free filename.')


def stop_presence():
    global presence, presence_log
    if presence and presence.poll() is None:
        presence.terminate()
        try:
            presence.wait(timeout=4)
        except sp.TimeoutExpired:
            presence.kill()
            presence.wait()
    if presence_log:
        presence_log.close()
    presence = presence_log = None


def external_presence():
    """Observe same-user desktop workers without taking ownership of them."""
    for entry in Path('/proc').iterdir():
        if not entry.name.isdigit():
            continue
        try:
            if entry.stat().st_uid != os.getuid():
                continue
            args = (entry/'cmdline').read_bytes().split(b'\0')
            if any(Path(os.fsdecode(arg)).name == 'resolve_presence.py' for arg in args[1:3]):
                if not presence or int(entry.name) != presence.pid:
                    return True
        except (OSError, ValueError):
            continue
    return False


def desktop(name, data):
    global presence, presence_log
    action = data['action']
    if name == 'settings':
        if action == 'modules':
            if 'id' in data:
                set_module_enabled(data['id'], data.get('enabled'))
            return web_registry(availability=True)
        if action in ('preferences','chains'):
            path = folders_file().with_name('studio-chains.json' if action=='chains' else 'utility-settings.json')
            if 'settings' in data:
                path.parent.mkdir(parents=True, exist_ok=True)
                with tempfile.NamedTemporaryFile('w', dir=path.parent, delete=False) as f:
                    json.dump(data['settings'], f)
                Path(f.name).replace(path)
            return json.loads(path.read_text()) if path.exists() else {}
        if action == 'system':
            return system_info.inspect()
        if action == 'load':
            return dict(folders=load_folders())
        if action == 'save':
            return dict(folders=save_folders(data['folders']))
        if action == 'pick':
            return dict(path=apps['convert'].dialog('--getexistingdirectory', Path.home()))
        raise ValueError('Invalid action.')
    if name == 'keyboard':
        if action not in ('status','enable','disable'):
            raise ValueError('Invalid keyboard action.')
        if action != 'status':
            method = {'enable':'unloadModule', 'disable':'loadModule'}[action]
            result = run('qdbus6', 'org.kde.kded6', '/kded', 'org.kde.kded6.'+method, 'appmenu')
            if result.lower() == 'false':
                raise ValueError('KDE declined the appmenu change.')
        modules = run('qdbus6', 'org.kde.kded6', '/kded', 'org.kde.kded6.loadedModules').split()
        enabled = 'appmenu' not in modules
        if action != 'status' and enabled != (action == 'enable'):
            raise ValueError('KDE did not apply the requested appmenu state.')
        return dict(running=enabled, message='Keyboard fix '+('enabled (appmenu unloaded).' if enabled else 'disabled (appmenu loaded).'))
    if action == 'settings':
        return presence_defaults()
    if action in ('save','start') and 'id' in data:
        saved = save_settings(dict(app_id=data['id'], image_key=data.get('key',''),
                                   hide_project=data.get('hide',True)))
        if action == 'save':
            return dict(saved, message='Saved to desktop settings. Restart any running presence to apply.')
    if action == 'stop':
        stop_presence()
    if action == 'start' and not external_presence():
        saved = presence_defaults()
        stop_presence()
        args = [sys.executable, '-u', str(LIB/'resolve_presence.py'), '--app-id', saved['app_id']]
        if saved['hide_project']:
            args.append('--hide-project-name')
        if saved['image_key']:
            args.append('--image-key='+saved['image_key'])
        presence_log = tempfile.TemporaryFile()
        presence = sp.Popen(args, stdout=presence_log, stderr=sp.STDOUT, stdin=sp.DEVNULL)
    if presence and presence.poll() is None:
        return {'message':'Presence worker running.', 'running':True, 'controllable':True}
    if external_presence():
        return dict(message='Presence running in the desktop app. Stop it there before using this switch.', running=True, controllable=False)
    if presence and presence.returncode:
        presence_log.seek(max(0, presence_log.tell()-600))
        return {'message':presence_log.read().decode(errors='replace') or 'Worker exited.', 'running':False, 'controllable':True}
    return {'message':'Presence worker stopped.', 'running':False, 'controllable':True}


uploads = {}
manager = None


def jobs():
    global manager
    with manager_lock:
        if manager is None:
            root = Path(os.environ.get('XDG_STATE_HOME') or Path.home()/'.local/state')
            try:
                manager = Jobs(root.resolve()/'media-tools')
            except BlockingIOError:
                raise ValueError('Another dashboard owns the queue. Use that window or stop it first.')
        return manager


manager_lock = threading.Lock()


def enqueue(tool, data):
    path = Path(data['path']).expanduser().resolve(strict=True)
    if not path.is_file():
        raise ValueError('Select a file.')
    data['path'] = str(path)
    config = {'resolve':'resolve-convert','crop':'video-remove-borders','png':'image-to-png'}.get(tool)
    folder_tool = tool
    if tool == 'image' and data.get('format') == 'png' and data.get('native'):
        config = 'image-to-png'
        folder_tool = 'png'
    configured = cli_settings(config)['OUT_DIR'] if config else ''
    folder = destination(folder_tool, path, configured, str(path) in uploads, data.get('choose'))
    if folder is None:
        folder = apps['convert'].dialog('--getexistingdirectory', Path.home())
        if not folder:
            raise ValueError('Folder selection cancelled.')
    return jobs().submit(tool, data, Path(check_folder(folder)).resolve())


def status(tool, key):
    try:
        job = jobs().get(key)
        result = job.get('result')
        if job.get('error'):
            result = dict(error=job['error'])
        if job['status'] == 'cancelled':
            result = dict(cancelled=True)
        label, percent = job['status'].capitalize(), job.get('percent')
        if job.get('prepared') and job['status'] in ('queued', 'running'):
            label = 'Saving encoded file'
    except ValueError as exc:
        label, percent, result = 'Expired', None, dict(error=str(exc))
    if tool == 'crop':
        return result or dict(stage=label, percent=percent)
    return dict(message=label, percent=percent, result=result)


class Dashboard(BaseHTTPRequestHandler):
    def send_header(self, key, value):
        if key.lower() == 'x-frame-options' and getattr(self,'tool',None):
            value = 'SAMEORIGIN'
        super().send_header(key, value)

    def dispatch(self):
        token = web_submission_guard.set(require_web_module) if self.command=='POST' else None
        try:
            return self.dispatch_request()
        except WebModuleDisabled as exc:
            if self.command=='POST':
                body=json.dumps(dict(error=str(exc),code='module_disabled',settings='/#settings/modules')).encode()
                content_type='application/json'
            else:
                body=('<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1">'
                      '<title>Tool disabled · MediaScripts</title><body style="background:#101315;color:#edf1f3;font:18px system-ui;padding:5vw">'
                      '<h1>Tool disabled</h1><p>'+html.escape(str(exc))+'</p>'
                      '<p><a style="color:#b2f581" href="/#settings/modules">Open Modules settings</a></p></body>').encode()
                content_type='text/html; charset=utf-8'
            self.send_response(403);self.send_header('Content-Type',content_type)
            self.send_header('Content-Length',str(len(body)));self.send_header('Cache-Control','no-store')
            self.send_header('X-Frame-Options','SAMEORIGIN');self.end_headers();self.wfile.write(body)
        finally:
            if token is not None:
                web_submission_guard.reset(token)

    def dispatch_request(self):
        if self.headers.get('Host') != host:
            return self.send_error(403)
        self.tool, _, endpoint = self.path[1:].partition('/')
        if self.command == 'POST' and self.headers.get('Origin') != url:
            return self.send_error(403)
        if self.path == '/ui-theme.css' and self.command == 'GET':
            self.send_response(200)
            self.send_header('Content-Type', 'text/css; charset=utf-8')
            self.send_header('Cache-Control', 'no-cache')
            self.end_headers()
            return self.wfile.write((LIB / 'ui-theme.css').read_bytes())
        if self.path == '/registry.json' and self.command == 'GET':
            return apps['convert'].Handler.send(self, web_registry(availability=True))
        definition = REGISTRY.get(self.tool) if self.tool in TOOLS else None
        if definition and not (self.command=='GET' and self.tool in VIDEO and endpoint.startswith(('status/','progress/'))):
            require_web_module(self.tool)
        if self.command == 'GET' and definition:
            if not endpoint and definition['redirect']:
                self.send_response(302);self.send_header('Location', '/#'+self.tool);self.end_headers();return
            if definition['adapter']=='workspace':
                assets = definition.get('assets',{})
                if endpoint in assets:
                    self.send_response(200);self.send_header('Content-Type','text/javascript; charset=utf-8');self.end_headers()
                    return self.wfile.write((HERE/assets[endpoint]).read_bytes())
                if endpoint and definition['serve']:
                    return REGISTRY.backend(self.tool).serve(self,endpoint)
                return apps['convert'].Handler.send(self,(HERE/definition['page']).read_bytes())
        if self.tool in VIDEO and self.command == 'GET':
            if endpoint.startswith(('progress/', 'status/')):
                return apps['convert'].Handler.send(self, status(self.tool, endpoint.split('/')[-1]))
            handler = apps[self.tool].Handler
            self.path = '/' + endpoint
            self.send = handler.send.__get__(self)
            return getattr(handler, 'do_'+self.command)(self)
        if self.path == '/' and self.command == 'GET':
            payload = json.dumps(web_registry(), ensure_ascii=True).replace('<', '\\u003c')
            page = (HERE/'index.html').read_text().replace('/*MODULE_REGISTRY*/null', payload)
            return apps['convert'].Handler.send(self, page.encode())
        if self.tool not in TOOLS or self.command != 'POST':
            return self.send_error(404)
        try:
            with locks[self.tool]:
                size = int(self.headers['Content-Length'])
                if endpoint == 'drop' and self.tool in (*VIDEO,*MEDIA) and size > 0 and self.headers.get('Content-Type') == 'application/octet-stream':
                    app = apps[self.tool]
                    result = app.receive(self, size) if self.tool == 'crop' else app.drop(self, size)
                    attr = 'staged' if self.tool == 'crop' else 'stage'
                    uploads[result['path']] = getattr(app, attr)
                    setattr(app, attr, None)
                elif endpoint == 'api' and self.headers.get('Content-Type') == 'application/json' and 0 < size <= (30000000 if self.tool=='music' else 1048576):
                    data = json.loads(self.rfile.read(size))
                    if self.tool=='ai':result=ai_tools.api(data,jobs(),apps['convert'].dialog)
                    elif self.tool=='downloader':result=downloader.dispatch(data,jobs(),apps['convert'].dialog)
                    elif self.tool == 'video':
                        if data['action']=='export':
                            if data.get('confirm') is not True:raise ValueError('Review and confirm the operation first')
                            if not data.get('id'):data['id']=video_tools.review(data)['id']
                            plan=video_tools.load(data['id'])
                            if plan['operation'] in ('lut','aspect'):folder=video_tools.home()
                            else:
                                folder=destination('video',Path(plan['inputs'][0]['path']),'',False,data.get('choose'))
                                if folder is None:
                                    picked=apps['convert'].dialog('--getexistingdirectory',Path.home())
                                    if not picked:raise ValueError('Output folder selection cancelled')
                                    folder=Path(check_folder(picked))
                            result=jobs().submit('video',dict(data,operation=plan['operation'],options=plan['options']),folder)
                        elif data['action']=='pick':result=dict(path=apps['convert'].dialog('--getopenfilename',Path.home()))
                        else:result=video_tools.api(data)
                    elif self.tool == 'scenepack':
                        if data['action'] in ('prepare','detect','characters','models','export'):
                            if data['action']=='export':
                                if data.get('confirm') is not True:raise ValueError('Review and confirm export first')
                                scenepack.api(dict(data,action='export_review'))
                                folder=destination('scenepack',Path(scenepack.load(data['id'])['meta']['path']),'',False,data.get('choose'))
                                if folder is None:
                                    picked=apps['convert'].dialog('--getexistingdirectory',Path.home())
                                    if not picked:raise ValueError('Export cancelled: no output directory chosen')
                                    folder=Path(check_folder(picked))
                            else:folder=scenepack.home()
                            result=jobs().submit('scenepack',data,folder)
                        elif data['action']=='pick':result=dict(path=apps['convert'].dialog('--getopenfilename',Path.home()))
                        else:result=scenepack.api(data)
                    elif self.tool == 'music':
                        action=data['action']
                        if action in ('scan','enrichment_scan'):
                            result=jobs().submit('music',data,music.home())
                        elif action=='recover':
                            if data.get('confirm') is not True:raise ValueError('Confirm inspected recovery first.')
                            result=jobs().submit('music',data,music.home())
                        elif action=='write':
                            if data.get('confirm') is not True:raise ValueError('Confirm the reviewed plan first.')
                            result=jobs().submit('music',dict(action='write',id=data['id']),music.home())
                        elif action=='pick':
                            result=dict(path=apps['convert'].dialog('--getexistingdirectory',Path.home()))
                        elif action=='preview':
                            source=music.track(data['path'])
                            result=studio.api(dict(action='preview',path=source['path'],track=0))
                        elif action=='download_art':
                            result=music_providers.download_art(data['url'])
                        elif action in ('search','release','artwork','commons_art','lyrics','fingerprint'):
                            result=music_providers.api(data)
                        else:result=music.api(data)
                    elif self.tool == 'queue':
                        result = jobs().action(data)
                    elif self.tool in VIDEO:
                        app = apps[self.tool]
                        if data['action'] == ('export' if self.tool == 'crop' else 'convert'):
                            selected = ('resolve' if data['preset']=='resolve' else 'convert') if self.tool in ('convert','resolve') and 'preset' in data else self.tool
                            result = enqueue(selected, data)
                        elif self.tool == 'crop':
                            result = app.process(data)
                        else:
                            result = app.handle(data)
                            if data['action'] == 'probe':
                                result['temporary'] = data['path'] in uploads
                    elif definition['adapter']=='workspace':
                        if data['action']=='enqueue' and definition['queue']:
                            result = enqueue(self.tool, data)
                        else:
                            result = REGISTRY.backend(self.tool).api(data)
                    elif self.tool not in MEDIA:
                        result = desktop(self.tool, data)
                    elif data['action'] in ('pick','match'):
                        result = apps[self.tool].handle(data)
                    elif self.tool=='background' and data['action'] in ('source','sample'):
                        path = Path(data['path']).expanduser().resolve(strict=True)
                        if not path.is_file():
                            raise ValueError('Select an image.')
                        result = images.source_info(path,data,preview=data['action']=='source')
                    elif self.tool in ('image','background') and data['action']=='preview':
                        path = Path(data['path']).expanduser().resolve(strict=True)
                        if not path.is_file():
                            raise ValueError('Select an image.')
                        result = images.preview(self.tool, path, data)
                    elif self.tool in ('cover','square') and data['action']=='preview':
                        path = Path(data['path']).expanduser().resolve(strict=True)
                        with tempfile.TemporaryDirectory() as tmp:
                            before, after = Path(tmp)/'original.png', Path(tmp)/('square.jpg' if self.tool=='square' else 'cover.png')
                            artwork(path, before, False)
                            artwork(path, after, self.tool=='square')
                            result = dict(before=images.thumbnail(before), after=images.thumbnail(after),
                                          size=after.stat().st_size, dimensions=run('magick','identify','-format','%wx%h',str(after)))
                    elif self.tool == 'audio' and data['action'] in ('tracks','preview'):
                        path = Path(data['path']).expanduser().resolve(strict=True)
                        result = audio.tracks(path) if data['action']=='tracks' else audio.process(path, data)
                    elif self.tool=="studio" and data["action"]!="enqueue":
                        result=studio.api(data)
                    elif data['action'] == 'enqueue':
                        result = enqueue(self.tool, data)
                    elif data['action'] == 'export':
                        result = export(self.tool, data)
                    else:
                        raise ValueError('Invalid request.')
                else:
                    return self.send_error(400)
        except WebModuleDisabled:
            raise
        except Exception as exc:
            result = {'error':str(exc)}
        apps['convert'].Handler.send(self, result)

    do_GET = do_POST = dispatch


last_library_scan=0
def scan_libraries(startup=False):
    global last_library_scan
    try:
        cfg=music.settings()
        interval=float(cfg.get('scanMinutes') or 0)
        if (startup and cfg.get('scanOnStart')) or interval>=1 and time.time()-last_library_scan>=interval*60:
            last_library_scan=time.time()
            for path in cfg.get('roots',[]):
                active=jobs().all()
                if not any(j['tool']=='music' and j['data'].get('path')==path and j['status'] in ('queued','running') for j in active):
                    jobs().submit('music',dict(action='scan',path=path),music.home())
        import music_state
        active=[j['data'].get('id') for j in manager.all() if j['tool']=='music' and j['data'].get('action')=='write' and j['status'] in ('queued','running')] if manager else []
        music_state.maintenance(active)
        scenepack.cleanup()
        downloader.cleanup(manager)
        ai_tools.cleanup()
        video_tools.cleanup(active=[j['data'].get('id') for j in manager.all() if j['tool']=='video' and j['status'] in ('queued','running')] if manager else [])
    except (ValueError,OSError):
        pass
    timer=threading.Timer(60,scan_libraries)
    timer.daemon=True
    timer.start()


if __name__ == '__main__':
    with ThreadingHTTPServer(('127.0.0.1', 0), Dashboard) as server:
        host = '127.0.0.1:' + str(server.server_port)
        url = 'http://' + host
        for app in apps.values():
            app.host, app.url = host, url
        signal.signal(signal.SIGTERM, signal.default_int_handler)
        scan_libraries(startup=True)
        print(url, ' • Ctrl+C to stop MediaScripts', flush=True)
        threading.Timer(.4, webbrowser.open, args=[url+('#'+os.environ['MEDIA_TOOLS_START_TOOL'] if os.getenv('MEDIA_TOOLS_START_TOOL') in ('ai','downloader') else '')]).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            if manager:
                manager.close()
            stop_presence()
