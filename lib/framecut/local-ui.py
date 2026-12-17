from fractions import Fraction
import secrets
import math
from collections import deque
import tempfile
from urllib.parse import unquote
import base64, json, os, re, shutil, subprocess, threading, webbrowser
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parent
import sys
sys.path.insert(0, str(ROOT.parent))
from media_settings import cli_settings, destination as export_folder, web_folder
TOOL = ['bash', str(ROOT.parent.parent/'bin/video-remove-borders')]
lock = threading.Lock()
downloads = Path.home() / 'Downloads'
staged = None

def receive(request, size):
    global staged
    name = Path(unquote(request.headers.get('X-Name',''))).name
    if not name or name in ('.','..') or any(ord(ch)<32 for ch in name) or size<=0:
        raise ValueError('Drop a single video file.')
    downloads.mkdir(exist_ok=True)
    if size > shutil.disk_usage(downloads).free:
        raise ValueError('Insufficient space for a local copy. Use Browse instead.')
    folder = tempfile.TemporaryDirectory(prefix='.framecut-', dir=downloads)
    try:
        dest = Path(folder.name) / name
        with dest.open('xb') as f:
            while size:
                chunk=request.rfile.read(min(size, 1024*1024))
                if not chunk:
                    raise ValueError('Incomplete transfer')
                f.write(chunk)
                size-=len(chunk)
        if staged:
            staged.cleanup()
        staged=folder
        return dict(path=str(dest))
    except Exception:
        folder.cleanup()
        raise

def run(*args):
    return subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, errors='replace')

jobs = {}

def export_job(key, data):
    try:
        jobs[key] = process(data, key)
    except Exception as exc:
        jobs[key] = dict(error=str(exc) or 'Export failed')
    finally:
        lock.release()

def process(data, key=None, work_dir=None, on_progress=None):
    if data['action']=='match':
        try:
            source=Path(data['path'])
            if (source.is_absolute() and source.name==data['name'] and
                    source.is_file() and not source.is_symlink()):
                stat=source.stat()
                if stat.st_size==data['size'] and abs(stat.st_mtime_ns//1000000-data['modified'])<=1:
                    return dict(path=str(source))
        except (OSError, ValueError):
            pass
        return dict(path='')
    if data['action']=='pick':
        if not shutil.which('kdialog'):
            raise ValueError('Install kdialog or paste the full file path.')
        picked=subprocess.run(['kdialog','--getopenfilename',str(Path.home())],stdout=subprocess.PIPE,text=True)
        return dict(path=picked.stdout.rstrip('\n') if picked.returncode==0 else '')
    path = Path(data['path']).expanduser().resolve(strict=True)
    if not path.is_file() or '\n' in str(path):
        raise ValueError('Choose a regular video file.')
    config=cli_settings('video-remove-borders')
    ffprobe=config['FFPROBE'] or 'ffprobe'
    if data['action']=='analyse':
        report=run(*TOOL,'--analyze','--',str(path)).stdout
        result=re.search(r'== Result: (\w+) ==\s+Source:\s+(\d+)x(\d+)',report)
        if not result:
            raise ValueError(report[-800:])
        status,w,h=result.groups()
        crop=re.search(r'Proposed crop:\s+crop=(\d+:\d+:\d+:\d+)',report)
        duration=run(ffprobe,'-v','error','-show_entries','format=duration','-of','csv=p=0',str(path)).stdout
        meta=run(ffprobe,'-v','error','-select_streams','V:0','-show_entries','stream=sample_aspect_ratio:stream_side_data=rotation','-of','json',str(path))
        stream=json.loads(meta.stdout)['streams'][0]
        ratio=stream.get('sample_aspect_ratio','')
        sar=1
        if re.fullmatch(r'[1-9]\d*:[1-9]\d*',ratio):
            a,b=map(int,ratio.split(':'))
            sar=a/b
            if any(x.get('rotation',0)%180 for x in stream.get('side_data_list',[])):
                sar=1/sar
        return dict(savedFolder=web_folder('crop'),defaults={k:config[k] for k in ('ENCODER','QUALITY','OUT_DIR')},sar=sar,status=status,w=int(w),h=int(h),crop=crop[1] if crop else '',
                    seconds=float(duration),path=str(path))
    if data['action']=='analyse_frame':
        try:
            seconds=float(data['time'])
        except (KeyError, TypeError, ValueError):
            raise ValueError('Choose a valid preview position.') from None
        if not math.isfinite(seconds) or seconds < 0:
            raise ValueError('Choose a valid preview position.')
        limit=config.get('LIMIT') or '24'
        if not re.fullmatch(r'\d+',limit) or not 0 <= int(limit) <= 255:
            raise ValueError('Crop black threshold LIMIT must be between 0 and 255.')
        # Inspect one original-resolution frame, then scale that same frame for
        # display. skip=0 prevents cropdetect ignoring the first decoded frame.
        result=subprocess.run(
            [config['FFMPEG'] or 'ffmpeg','-nostdin','-hide_banner','-v','info',
             '-ss',str(seconds),'-i',str(path),'-map','0:V:0','-frames:v','1',
             '-vf',f'cropdetect=limit={limit}:round=2:skip=0,showinfo,scale=min(1280\\,iw):-2',
             '-q:v','3','-f','mjpeg','-'],
            stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        log=result.stderr.decode(errors='replace')
        crops=re.findall(r'crop=(\d+):(\d+):(\d+):(\d+)',log)
        dimensions=re.search(r'Parsed_showinfo[^\n]*\bs:(\d+)x(\d+)',log)
        if result.returncode or not result.stdout or not dimensions or not crops:
            raise ValueError('No usable border suggestion at this frame. Try a brighter frame or edit the margins manually.')
        width,height=map(int,dimensions.groups())
        w,h,x,y=map(int,crops[-1])
        if min(w,h)<2 or min(x,y)<0 or x+w>width or y+h>height:
            raise ValueError('No usable border suggestion at this frame. Existing margins are unchanged.')
        return dict(crop=f'{w}:{h}:{x}:{y}',w=width,h=height,time=seconds,
                    src='data:image/jpeg;base64,'+base64.b64encode(result.stdout).decode())
    if data['action']=='frame':
        seconds=float(data['time'])
        jpg=subprocess.check_output([config['FFMPEG'] or 'ffmpeg','-nostdin','-v','error','-ss',str(seconds),'-i',str(path),
            '-map','0:V:0','-frames:v','1','-vf','scale=min(1280\\,iw):-2','-q:v','3','-f','mjpeg','-'])
        if not jpg:
            raise ValueError('No frame here. Try an earlier position.')
        return dict(src='data:image/jpeg;base64,'+base64.b64encode(jpg).decode())
    if data['action']=='export':
        if not re.fullmatch(r'\d{1,6}(:\d{1,6}){3}',data['crop']):
            raise ValueError('Invalid crop')
        temporary=staged and path.parent==Path(staged.name).resolve()
        destination=work_dir or export_folder('crop',path,config['OUT_DIR'],temporary,data.get('choose'))
        if destination is None:
            if not shutil.which('kdialog'):
                raise ValueError('Install kdialog to choose an export folder, or paste the original file path.')
            choice=subprocess.run(['kdialog','--title','Framecut — Choose export folder',
                                   '--getexistingdirectory',str(downloads)],
                                  stdout=subprocess.PIPE,text=True)
            if choice.returncode==1:
                return dict(cancelled=True)
            if choice.returncode or not choice.stdout.strip():
                raise ValueError('Could not open the KDE folder picker.')
            destination=Path(choice.stdout.rstrip('\n')).resolve(strict=True)
            if not destination.is_dir() or (staged and destination.is_relative_to(Path(staged.name).resolve())):
                raise ValueError('Select a folder outside the temporary clip directory.')
        probe=run(ffprobe,'-v','error','-select_streams','V:0','-show_entries',
                  'format=duration:stream=nb_frames,avg_frame_rate','-of','json',str(path))
        meta=json.loads(probe.stdout)
        duration=meta.get('format',{}).get('duration','')
        seconds=float(duration) if re.fullmatch(r'\d+(?:\.\d+)?',duration) else 0
        video=meta['streams'][0]
        total=video.get('nb_frames','')
        frames=int(total) if total.isdigit() else 0
        if not frames and seconds:
            try:
                frames=round(seconds*Fraction(video.get('avg_frame_rate','0')))
            except (ValueError,ZeroDivisionError):
                frames=0
        frame=0
        percent=0
        cmd=[*TOOL,'--yes','--crop',data['crop'],'--encoder',data['encoder'],
             '--container',data['container'],'--quality',str(int(data['quality'])),
             '--out-dir',str(destination),'--',str(path)]
        jobs[key]=dict(stage='Encoding',percent=0 if seconds or frames else None)
        log=deque(maxlen=30)
        output=None
        with subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT,text=True,errors='replace',
                              env=dict(os.environ,FRAMECUT_PROGRESS='1')) as proc:
            for line in proc.stdout:
                field,_,value=line.strip().partition('=')
                if field=='frame' and value.isdigit():
                    frame=int(value)
                elif field=='out_time_us':
                    # Copied artwork can leave the muxer's timestamp unavailable.
                    if seconds and value.isdigit():
                        fraction=int(value)/1_000_000/seconds
                    elif frames:
                        fraction=frame/frames
                    else:
                        continue
                    percent=max(percent,min(99,int(100*fraction)))
                    jobs[key]=dict(stage='Encoding',percent=percent)
                    if on_progress:
                        on_progress(percent)
                elif line.strip()=='progress=end':
                    jobs[key]=dict(stage='Verifying output',percent=99)
                else:
                    log.append(line)
                    match=re.search(r'ENCODE COMPLETE: (.*)  \(',line)
                    if match:
                        output=match[1]
        if proc.returncode or not output:
            raise ValueError(''.join(log)[-900:] or 'Export failed')
        return dict(output=output,percent=100)
    raise ValueError('Unknown operation')

class Handler(BaseHTTPRequestHandler):
    def send(self,body,kind='application/json'):
        self.send_response(200)
        self.send_header('Content-Type',kind)
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        if self.headers.get('Host') == host and self.path == '/ui-theme.css':
            self.send_response(200)
            self.send_header('Content-Type', 'text/css; charset=utf-8')
            self.send_header('Cache-Control', 'no-cache')
            self.end_headers()
            return self.wfile.write((ROOT.parent / 'ui-theme.css').read_bytes())
        if self.headers.get('Host')==host and self.path.startswith('/progress/'):
            key=self.path.removeprefix('/progress/')
            return self.send(json.dumps(jobs.get(key,dict(error='Export status expired'))).encode())
        if self.path!='/' or self.headers.get('Host')!=host:
            return self.send_error(404)
        self.send((ROOT/'local-ui.html').read_bytes(),'text/html; charset=utf-8')
    def do_POST(self):
        if (self.path not in ('/api','/drop') or self.headers.get('Host')!=host or
            self.headers.get('Origin')!=url or self.headers.get('Content-Type')!=('/drop'==self.path and 'application/octet-stream' or 'application/json')):
            return self.send_error(403)
        try:
            size=int(self.headers['Content-Length'])
            if not lock.acquire(False):
                raise ValueError('Another task is running.')
            background=False
            try:
                if self.path=='/drop':
                    response=receive(self,size)
                elif 0<size<16384:
                    data=json.loads(self.rfile.read(size))
                    if data['action']=='export':
                        if len(jobs)>=32:
                            del jobs[next(iter(jobs))]
                        key=secrets.token_hex(16)
                        jobs[key]=dict(stage='Preparing export')
                        threading.Thread(target=export_job,args=(key,data),daemon=False).start()
                        background=True
                        response=dict(job=key)
                    else:
                        response=process(data)
                else:
                    raise ValueError('Invalid request')
            finally:
                if not background:
                    lock.release()
        except Exception as e:
            response=dict(error=str(e) or 'Processing failed')
        self.send(json.dumps(response).encode())

if __name__=='__main__':
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    host='127.0.0.1:'+str(server.server_port)
    url='http://'+host
    print(url,' • Ctrl+C to stop',flush=True)
    threading.Timer(.4,webbrowser.open,args=[url]).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()
