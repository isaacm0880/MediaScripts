import secrets, json, os, shutil, subprocess as sp, tempfile, threading, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

import sys
LIB = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LIB))
from media_settings import cli_settings, destination, web_folder
resolve_mode = '--resolve' in sys.argv
lock = threading.Lock()
stage = None
progress = {}
downloads = Path.home() / 'Downloads'
profiles = {
    'mp4': ('mp4','libx264','aac'),
    'hevc': ('mp4','libx265','aac'),
    'mkv': ('mkv','libx264','flac'),
    'mov': ('mov','prores_ks','pcm_s24le'),
    'webm': ('webm','libvpx-vp9','libopus'),
    'avi': ('avi','mpeg4','libmp3lame'),
    'gpu': ('mp4','h264_vaapi','aac'),
    'gpu265': ('mp4','hevc_vaapi','aac')
}

def probe(path,config=None):
    config=config or {}
    p=sp.run([config.get('FFPROBE') or 'ffprobe','-v','error','-show_streams','-show_format','-of','json',str(path)],capture_output=True,text=True)
    if p.returncode:
        raise ValueError(p.stderr[-500:] or 'Cannot open video.')
    j=json.loads(p.stdout)
    v=next((s for s in j['streams'] if s['codec_type']=='video' and not s['disposition'].get('attached_pic')),None)
    if not v:
        raise ValueError('No video track found.')
    tracks=[s for s in j['streams'] if s['codec_type']=='audio']
    labels=[]
    for i,s in enumerate(tracks):
        tags=s.get('tags',{})
        labels.append(' · '.join(filter(None,[str(i+1),tags.get('language'),s['codec_name'],str(s['channels'])+' ch',tags.get('title')])))
    return dict(name=path.name,video=f"{v['width']} × {v['height']} · {v['codec_name']}",tracks=labels,
                duration=float(j['format'].get('duration',0)),temporary=bool(stage and Path(stage.name).resolve()==path.parent))

def dialog(kind,start):
    if not shutil.which('kdialog'):
        raise ValueError('Install kdialog to use the KDE picker.')
    p=sp.run(['kdialog','--title','FrameConvert',kind,str(start)],stdout=sp.PIPE,text=True)
    if p.returncode==1:
        return ''
    if p.returncode:
        raise ValueError('KDE picker failed.')
    return p.stdout.rstrip('\n')

def drop(req,n):
    global stage
    name=Path(unquote(req.headers['X-Name'])).name
    if name in ('','..','.') or any(ord(c)<32 for c in name):
        raise ValueError('Invalid file name.')
    downloads.mkdir(exist_ok=True)
    if n>shutil.disk_usage(downloads).free:
        raise ValueError('Insufficient storage for the temporary copy. Use Browse.')
    tmp=tempfile.TemporaryDirectory(dir=downloads,prefix='.frameconvert-')
    path=Path(tmp.name)/name
    with path.open('xb') as f:
        while n:
            block=req.rfile.read(min(n,1048576))
            if not block:
                raise ValueError('Incomplete copy.')
            f.write(block)
            n-=len(block)
    if stage:
        stage.cleanup()
    stage=tmp
    return dict(path=str(path))

def convert(path,meta,d,work_dir=None,on_progress=None):
    global progress
    resolve_mode = d.get('preset', 'resolve' if globals()['resolve_mode'] else 'general') == 'resolve'
    cfg=cli_settings('resolve-convert') if resolve_mode else {}
    folder=work_dir or destination('resolve' if resolve_mode else 'convert',path,cfg.get('OUT_DIR'),
                       meta['temporary'],d.get('choose'))
    if folder is None:
        pick=dialog('--getexistingdirectory', downloads if meta['temporary'] else path.parent)
        if not pick:
            return dict(cancelled=True)
        folder=Path(pick).resolve(strict=True)
        if stage and folder.is_relative_to(Path(stage.name).resolve()):
            raise ValueError('Choose a permanent folder.')
    if resolve_mode and d.get('cli'):
        mode={'audio':'--audio-only','video':'--video-only','both':'--both'}[d['cli']]
        progress={'message':'Running Resolve CLI with shared settings…'}
        proc=sp.run(['bash',str(LIB.parent/'bin/resolve-convert'),mode,'--yes',
                     '--out-dir',str(folder),'--',str(path)],stdin=sp.DEVNULL,
                    stdout=sp.PIPE,stderr=sp.STDOUT,text=True,errors='replace')
        out=next((line.split('CONVERSION COMPLETE: ',1)[1] for line in proc.stdout.splitlines()
                  if 'CONVERSION COMPLETE: ' in line),None)
        if proc.returncode or not out:
            raise ValueError(proc.stdout[-1000:] or 'No output written.')
        return dict(output=out,audio=len(probe(Path(out),cfg)['tracks']))
    cmd=[cfg.get('FFMPEG') or 'ffmpeg','-nostdin','-hide_banner','-v','error','-progress','pipe:1']
    if resolve_mode:
        from resolve_options import build
        ext,args,count=build(path,meta,d)
        cmd+=args
    else:
        ext,video,audio=profiles[d['profile']]
        gpu=video.endswith('_vaapi')
        if gpu:
            nodes=sorted(Path('/dev/dri').glob('renderD*'))
            if not nodes:
                raise ValueError('No VA-API device available. Select a CPU preset.')
            node=next((p for p in nodes if 'amdgpu' in str((Path('/sys/class/drm')/p.name/'device/driver').resolve())),nodes[0])
            cmd+=['-vaapi_device',str(node)]
        cmd+=['-i',str(path),'-map','0:V:0']
        count=len(meta['tracks'])
        if count:
            if d['track']=='all':
                cmd+=['-map','0:a']
            else:
                idx=int(d['track'])
                if not 0<=idx<count:
                    raise ValueError('Invalid audio track.')
                cmd+=['-map',f'0:a:{idx}']
                count=1
            cmd+=['-c:a',audio,'-ar','48000']
            if audio in ('aac','libopus','libmp3lame'):
                cmd+=['-b:a','192k','-ac','2']
            elif d.get('stereo'):
                cmd+=['-ac','2']
        q={'high':17,'normal':21,'small':26}[d['quality']]
        cmd+=['-c:v',video,'-vf','pad=ceil(iw/2)*2:ceil(ih/2)*2'+(',format=nv12,hwupload' if gpu else '')]
        if gpu:
            cmd+=['-qp',str(q)]
        elif video=='prores_ks':
            cmd+=['-profile:v','2','-pix_fmt','yuv422p10le']
        else:
            cmd+=['-pix_fmt','yuv420p']
            if video=='mpeg4':
                cmd+=['-q:v',str({17:2,21:4,26:7}[q])]
            else:
                cmd+=['-crf',str(q+10 if ext=='webm' else q)]
                if ext=='webm':
                    cmd+=['-b:v','0','-row-mt','1','-cpu-used','4']
        if ext=='mp4':
            cmd+=['-movflags','+faststart']
            if video in ('libx265','hevc_vaapi'):
                cmd+=['-tag:v','hvc1']
    progress={'message':'Converting…'}
    with tempfile.TemporaryDirectory(dir=folder,prefix='.frameconvert-') as work:
        target=Path(work)/('result.'+ext)
        with tempfile.TemporaryFile() as log:
            with sp.Popen(cmd+[str(target)],stdout=sp.PIPE,stderr=log,text=True) as proc:
                for line in proc.stdout:
                    if line.startswith('out_time_us=') and meta['duration']:
                        val=line.strip().split('=')[1]
                        if val.isdigit():
                            progress={'message':'Converting…','percent':min(99,int(int(val)/10000/meta['duration']))}
                            if on_progress:
                                on_progress(progress['percent'])
            if proc.returncode:
                log.seek(max(0,log.tell()-1100))
                raise ValueError(log.read().decode(errors='replace') or 'Encoder failed.')
        progress={'message':'Verifying streams…'}
        if len(probe(target,cfg)['tracks'])!=count:
            raise ValueError('Audio verification failed.')
        for i in range(10000):
            output=folder/(path.stem+((cfg['OUT_SUFFIX'] or ' - Resolve') if resolve_mode else '-converted')+(f'-{i}' if i else '')+'.'+ext)
            try:
                fd=os.open(output,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o644)
            except FileExistsError:
                continue
            os.close(fd)
            try:
                os.replace(target,output)
            except OSError:
                output.unlink(missing_ok=True)
                raise
            return dict(output=str(output),audio=count)
        raise ValueError('No free output name.')

def handle(d,work_dir=None,on_progress=None):
    resolve_mode = d.get('preset', 'resolve' if globals()['resolve_mode'] else 'general') == 'resolve'
    action=d['action']
    if action=='pick':
        return dict(path=dialog('--getopenfilename',Path.home()))
    if action=='match':
        p=Path(d['path'])
        if p.is_absolute() and p.name==d['name'] and p.is_file() and not p.is_symlink():
            st=p.stat()
            if st.st_size==d['size'] and abs(st.st_mtime_ns//1000000-d['modified'])<=1:
                return dict(path=str(p))
        return dict(path='')
    path=Path(d['path']).expanduser().resolve(strict=True)
    if not path.is_file():
        raise ValueError('Choose a video file.')
    cfg=cli_settings('resolve-convert') if resolve_mode else {}
    meta=probe(path,cfg)
    meta['defaults']={k:v for k,v in cfg.items() if k not in ('FFMPEG','FFPROBE')}
    meta['savedFolder']=web_folder('resolve' if resolve_mode else 'convert')
    if action=='probe':
        return meta
    if action=='convert':
        return convert(path,meta,d,work_dir,on_progress)
    raise ValueError('Invalid operation.')

results = {}

def worker(job,d):
    try:
        results[job]=handle(d)
    except Exception as exc:
        results[job]=dict(error=str(exc))
    finally:
        lock.release()

class Handler(BaseHTTPRequestHandler):
    def send(self,obj):
        html=isinstance(obj,bytes)
        body=obj if html else json.dumps(obj).encode()
        self.send_response(200)
        self.send_header('Content-Type','text/html; charset=utf-8' if html else 'application/json')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        if self.headers.get('Host') == host and self.path == '/ui-theme.css':
            self.send_response(200)
            self.send_header('Content-Type', 'text/css; charset=utf-8')
            self.send_header('Cache-Control', 'no-cache')
            self.end_headers()
            return self.wfile.write((Path(__file__).resolve().parent.parent / 'ui-theme.css').read_bytes())
        if self.headers.get('Host')==host and self.path.startswith('/status/'):
            key=self.path.split('/')[-1]
            return self.send(dict(progress, result=results.get(key)))
        if self.headers.get('Host')!=host or self.path not in ('/','/status'):
            return self.send_error(404)
        if self.path=='/status':
            return self.send(progress)
        page=Path(__file__).with_name('index.html').read_bytes()
        self.send(page.replace(b'const resolveMode=false', b'const resolveMode=true') if resolve_mode else page)
    def do_POST(self):
        global progress
        if self.headers.get('Host')!=host or self.headers.get('Origin')!=url or self.headers.get('Content-Type')!={'/api':'application/json','/drop':'application/octet-stream'}.get(self.path,'invalid'):
            return self.send_error(403)
        if not lock.acquire(False):
            return self.send(dict(error='Another operation is running.'))
        background=False
        try:
            progress={}
            n=int(self.headers['Content-Length'])
            if n<=0 or (self.path!='/drop' and n>32768):
                raise ValueError('Invalid request size.')
            if self.path=='/drop':
                result=drop(self,n)
            else:
                d=json.loads(self.rfile.read(n))
                if d['action']=='convert':
                    job=secrets.token_hex(16)
                    threading.Thread(target=worker,args=(job,d),daemon=False).start()
                    background=True
                    result=dict(job=job)
                else:
                    result=handle(d)
        except Exception as exc:
            result=dict(error=str(exc))
        finally:
            if not background:
                lock.release()
        self.send(result)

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
