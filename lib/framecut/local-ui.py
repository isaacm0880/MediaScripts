import tempfile
from urllib.parse import unquote
import base64, json, os, re, shutil, subprocess, threading, webbrowser
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parent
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

def process(data):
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
    if data['action']=='analyse':
        report=run(*TOOL,'--analyze','--',str(path)).stdout
        result=re.search(r'== Result: (\w+) ==\s+Source:\s+(\d+)x(\d+)',report)
        if not result:
            raise ValueError(report[-800:])
        status,w,h=result.groups()
        crop=re.search(r'Proposed crop:\s+crop=(\d+:\d+:\d+:\d+)',report)
        duration=run('ffprobe','-v','error','-show_entries','format=duration','-of','csv=p=0',str(path)).stdout
        meta=run('ffprobe','-v','error','-select_streams','V:0','-show_entries','stream=sample_aspect_ratio:stream_side_data=rotation','-of','json',str(path))
        stream=json.loads(meta.stdout)['streams'][0]
        ratio=stream.get('sample_aspect_ratio','')
        sar=1
        if re.fullmatch(r'[1-9]\d*:[1-9]\d*',ratio):
            a,b=map(int,ratio.split(':'))
            sar=a/b
            if any(x.get('rotation',0)%180 for x in stream.get('side_data_list',[])):
                sar=1/sar
        return dict(sar=sar,status=status,w=int(w),h=int(h),crop=crop[1] if crop else '',
                    seconds=float(duration),path=str(path))
    if data['action']=='frame':
        seconds=float(data['time'])
        jpg=subprocess.check_output(['ffmpeg','-nostdin','-v','error','-ss',str(seconds),'-i',str(path),
            '-map','0:V:0','-frames:v','1','-vf','scale=min(1280\\,iw):-2','-q:v','3','-f','mjpeg','-'])
        if not jpg:
            raise ValueError('No frame here. Try an earlier position.')
        return dict(src='data:image/jpeg;base64,'+base64.b64encode(jpg).decode())
    if data['action']=='export':
        if not re.fullmatch(r'\d{1,6}(:\d{1,6}){3}',data['crop']):
            raise ValueError('Invalid crop')
        destination=path.parent
        if staged and path.parent==Path(staged.name).resolve():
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
            if not destination.is_dir() or destination.is_relative_to(path.parent):
                raise ValueError('Select a folder outside the temporary clip directory.')
        r=run(*TOOL,'--yes','--crop',data['crop'],'--encoder',data['encoder'],
              '--container',data['container'],'--quality',str(int(data['quality'])),
              '--out-dir',str(destination),'--',str(path))
        out=re.search(r'ENCODE COMPLETE: (.*)  \(',r.stdout)
        if r.returncode or not out:
            raise ValueError(r.stdout[-900:])
        return dict(output=out[1])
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
            try:
                if self.path=='/drop':
                    response=receive(self,size)
                elif 0<size<16384:
                    response=process(json.loads(self.rfile.read(size)))
                else:
                    raise ValueError('Invalid request')
            finally:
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
