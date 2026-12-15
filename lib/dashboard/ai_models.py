"""Optional central model registry; pinned assets, explicit installation, no inference downloads."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import tempfile
import time
from urllib.request import Request,urlopen

CATALOG=json.loads(Path(__file__).with_name('ai_catalog.json').read_text())
DEFAULTS=dict(modelDir='',backend='cpu',threads=4,tile=128,memoryGiB=12,segmentSeconds=2,gpu=0,whisperCLI='',realSRCLI='',rifeCLI='')


def home():
    root=Path(os.getenv('XDG_STATE_HOME') or Path.home()/'.local/state')/'media-tools/ai'
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    return root


def save(path,value):
    path=Path(path);path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w',dir=path.parent,delete=False) as f:
        json.dump(value,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno());name=f.name
    os.replace(name,path)


def settings(values=None):
    path=home()/'settings.json';out={**DEFAULTS,**(json.loads(path.read_text()) if path.exists() else {})}
    if values is not None:
        if not isinstance(values,dict) or set(values)-set(DEFAULTS):raise ValueError('Unknown AI preference')
        out.update(values)
        if out['backend'] not in ('cpu','vulkan'):raise ValueError('Choose CPU or explicit Vulkan; ROCm/CUDA are not assumed available')
        for key,low,high in [('threads',1,16),('tile',32,512),('memoryGiB',2,28),('segmentSeconds',1,10),('gpu',0,15)]:
            if not isinstance(out[key],int) or not low<=out[key]<=high:raise ValueError('Invalid '+key)
        if out['modelDir']:
            p=Path(out['modelDir']).expanduser()
            if not p.is_absolute() or not p.is_dir() or p.is_symlink() or not os.access(p,os.W_OK):raise ValueError('Choose an existing writable absolute model directory')
            out['modelDir']=str(p.resolve())
        for key in ('whisperCLI','realSRCLI','rifeCLI'):
            if out[key] and (not Path(out[key]).is_absolute() or not os.access(out[key],os.X_OK)):raise ValueError('Runtime must be an existing executable absolute path')
        save(path,out)
    return out


def root():
    configured=settings()['modelDir']
    p=Path(configured or home()/'models')
    if configured and not p.is_dir():raise ValueError('Configured model storage is unavailable; reconnect it before continuing')
    if not configured:p.mkdir(mode=0o700,parents=True,exist_ok=True)
    return p


def registry():
    path=home()/'registry.json'
    return json.loads(path.read_text()) if path.exists() else {}


def register(key,value):
    with (home()/'registry.lock').open('a') as guard:
        fcntl.flock(guard,fcntl.LOCK_EX)
        records=registry()
        if value is None:records.pop(key,None)
        else:records[key]=value
        save(home()/'registry.json',records)


def valid(path,spec):
    path=Path(path)
    if not path.is_file() or path.stat().st_size!=spec['bytes']:return False
    algorithm='sha256' if 'sha256' in spec else 'sha1'
    digest=hashlib.new(algorithm)
    if algorithm=='sha1':digest.update(('blob '+str(spec['bytes'])+'\0').encode())
    with path.open('rb') as f:
        while chunk:=f.read(1024*1024):digest.update(chunk)
    return digest.hexdigest()==spec.get('sha256',spec.get('gitsha1'))


def location(key):
    if key not in CATALOG:raise ValueError('Unknown AI model')
    record=registry().get(key);return Path(record['path']) if record else root()/key


def require(key):
    if key=='legacy-u2net':
        record=registry().get(key)
        if not record:raise ValueError('Record the existing U²-Net fingerprint explicitly first')
        path=Path(record['path'])/record['filename']
        if not valid(path,dict(bytes=record['bytes'],sha256=record['sha256'])):raise ValueError('Existing U²-Net model changed')
        return path.parent
    path=location(key)
    if not all(valid(path/f['name'],f) for f in CATALOG[key]['files']):raise ValueError('Model missing or changed: '+CATALOG[key]['name']+'. Install or adopt it explicitly in Models.')
    return path


def adopt(key,path):
    if key=='legacy-u2net':
        import system_info,video_common
        selected=Path(path).expanduser().resolve(strict=True);known=system_info.model()
        if known is None or selected!=known.resolve():raise ValueError('Choose the existing background tool model')
        register(key,dict(path=str(selected.parent),filename=selected.name,bytes=selected.stat().st_size,sha256=video_common.digest(selected),owned=False,verified=time.time()))
        return dict(message='Existing U²-Net fingerprint recorded; no files moved/downloaded.')
    path=Path(path).expanduser().resolve(strict=True)
    if path.is_file():path=path.parent
    if not all(valid(path/f['name'],f) for f in CATALOG[key]['files']):raise ValueError('Existing files do not match the pinned model integrity checks')
    register(key,dict(path=str(path),owned=False,verified=time.time()))
    return dict(message='Verified existing model reused; no files moved or downloaded.')


def discover():
    """Inspect only known model locations, never scan media directories."""
    import scene_models
    found=[]
    for key in CATALOG:
        paths=[]
        if key in scene_models.CATALOG:paths.append(scene_models.home())
        if key.startswith('whisper-'):
            paths.extend([Path.home()/'.cache/whisper',Path.home()/'.local/share/whisper.cpp/models'])
        if key=='whisper-onnx-tiny':paths.extend((Path.home()/'.cache/huggingface/hub/models--csukuangfj--sherpa-onnx-whisper-tiny/snapshots').glob('*'))
        if key=='whisper-ct2-large':paths.extend((Path.home()/'.cache/huggingface/hub/models--Systran--faster-whisper-large-v3/snapshots').glob('*'))
        for path in paths:
            if all((path/f['name']).is_file() for f in CATALOG[key]['files']):found.append(dict(key=key,path=str(path)))
    import system_info
    legacy=system_info.model()
    return dict(candidates=found,backgroundModel=str(legacy) if legacy else None,backgroundRuntime=system_info.ai_python())


def install(key,confirm,report=lambda p:None):
    if confirm is not True:raise ValueError('Review size/licence and explicitly request installation')
    if key not in CATALOG:raise ValueError('Unknown model')
    existing=location(key)
    if key in registry() and all(valid(existing/f['name'],f) for f in CATALOG[key]['files']):return dict(output='',message='Compatible verified model is already registered; no duplicate download.')
    base=root();lock=base/('.'+key+'.lock')
    with lock.open('a') as guard:
        fcntl.flock(guard,fcntl.LOCK_EX)
        target=base/key;target.mkdir(mode=0o700,exist_ok=True)
        if target.is_symlink():raise ValueError('Unsafe model directory')
        (target/'.mediascripts-model').write_text(key)
        specs=CATALOG[key]['files'];total=sum(f['bytes'] for f in specs);done=0
        for spec in specs:
            dest=target/spec['name'];part=target/(spec['name']+'.part')
            if valid(dest,spec):done+=spec['bytes'];continue
            if dest.exists():raise ValueError('A different file occupies this model name; inspect and uninstall explicitly')
            if part.exists() and part.stat().st_size>spec['bytes']:part.unlink()
            offset=part.stat().st_size if part.exists() else 0
            if shutil.disk_usage(base).free<spec['bytes']-offset+1024*1024:raise ValueError('Insufficient model storage; checkpoint retained')
            headers={'Range':f'bytes={offset}-'} if offset else {}
            with urlopen(Request(spec['url'],headers=headers),timeout=30) as response:
                if offset and response.status!=206:offset=0
                if offset and not response.headers.get('Content-Range','').startswith('bytes '+str(offset)+'-'):raise ValueError('Invalid resume response; checkpoint retained')
                with part.open('ab' if offset else 'wb') as output:
                    count=offset
                    while chunk:=response.read(1024*512):
                        count+=len(chunk)
                        if count>spec['bytes']:raise ValueError('Unexpected model size')
                        output.write(chunk);report(100*(done+count)/total)
                    output.flush();os.fsync(output.fileno())
            if not valid(part,spec):
                part.unlink(missing_ok=True);raise ValueError('Model integrity check failed; no model installed')
            os.link(part,dest);part.unlink();done+=spec['bytes']
        register(key,dict(path=str(target),owned=True,verified=time.time()))
    return dict(output='',message='Model installed and verified. No inference started.')


def uninstall(key):
    if key=='legacy-u2net':
        register(key,None);return dict(message='Recorded fingerprint removed; existing background tool and external model remain unchanged.')
    with (home()/'active-inference.lock').open('a') as active:
        try:fcntl.flock(active,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise ValueError('AI inference is active; finish or cancel it before removing models') from None
        path=location(key)
        with (root()/('.'+key+'.lock')).open('a') as guard:
            fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
            if path==root()/key and not path.is_symlink() and (path/'.mediascripts-model').is_file() and (path/'.mediascripts-model').read_text()==key:
                for f in CATALOG[key]['files']:
                    (path/f['name']).unlink(missing_ok=True);(path/(f['name']+'.part')).unlink(missing_ok=True)
                (path/'.mediascripts-model').unlink(missing_ok=True)
                try:path.rmdir()
                except OSError:pass
            register(key,None)
        return dict(message='Managed model removed. Adopted external files are preserved.')

def executable(kind):
    name={'captions':'whisper-cli','upscale':'realsr-ncnn-vulkan','interpolate':'rife-ncnn-vulkan'}[kind]
    override=settings()[{'captions':'whisperCLI','upscale':'realSRCLI','interpolate':'rifeCLI'}[kind]]
    local=Path(os.getenv('XDG_DATA_HOME') or Path.home()/'.local/share')/'media-tools/ai-bin'/name
    result=override or (str(local) if local.is_file() else shutil.which(name))
    if not result:raise ValueError(name+' is missing; install the optional runtime or select its executable in Settings')
    return result


def catalog():
    models=[];records=registry()
    for key,spec in CATALOG.items():
        path=location(key);files=spec['files'];present=all((path/f['name']).is_file() for f in files)
        models.append(dict(key=key,**spec,bytes=sum(f['bytes'] for f in files),storage=sum(p.stat().st_size for f in files for p in (path/f['name'],path/(f['name']+'.part')) if p.is_file()) if path.is_dir() else 0,installed=present,path=str(path),verified=records.get(key,{}).get('verified'),owned=records.get(key,{}).get('owned',False)))
    import system_info
    legacy=system_info.model()
    if legacy:
        models.append(dict(key='legacy-u2net',name='Existing U²-Net background model',kind='background',description='Existing local background model; record its fingerprint without moving or downloading it.',license='Original U²-Net upstream terms; existing user-installed artifact',source='https://github.com/xuebinqin/U-2-Net',runtime=system_info.ai_python(),hardware='CPU ONNX runtime, existing background tool',files=[],bytes=legacy.stat().st_size,storage=legacy.stat().st_size,installed=True,path=str(legacy),verified=records.get('legacy-u2net',{}).get('verified'),owned=False,legacy=True))
    return dict(models=models,settings=settings(),discovery=discover(),diagnostics=diagnostics())


def diagnostics():
    result=dict(backend=settings()['backend'],gpuVerified=False,rocm='Not enabled: no verified RX 6800 ROCm inference',policy='One serial AI job at a time; CPU default. No automatic model downloads.')
    for kind in ('captions','upscale','interpolate'):
        try:result[kind]=executable(kind)
        except ValueError as exc:result[kind]=str(exc)
    result['ffmpeg']=shutil.which('ffmpeg');result['cmake']=shutil.which('cmake')
    import system_info
    result['sharedONNXPython']=system_info.ai_python()
    try:
        check=sp.run([system_info.ai_python(),'-c','import onnxruntime as o;print(o.__version__);print(o.get_available_providers())'],capture_output=True,text=True,timeout=8)
        result['ONNXRuntime']=check.stdout.strip() if check.returncode==0 else 'Optional shared ONNX runtime missing'
    except (OSError,sp.TimeoutExpired):result['ONNXRuntime']='Optional shared ONNX runtime unavailable'
    result['stemRuntime']=str(Path(os.getenv('XDG_DATA_HOME') or Path.home()/'.local/share')/'media-tools/ai-stems/bin/python')
    for family,packages in [('ai-asr',['sherpa-onnx','faster-whisper','ctranslate2']),('ai-stems',['torch','torchaudio','demucs','pillow'])]:
        python=Path(os.getenv('XDG_DATA_HOME') or Path.home()/'.local/share')/'media-tools'/family/'bin/python'
        if not python.is_file():result[family]='Not installed; optional explicit setup'
        else:
            code='import importlib.metadata as m;print("; ".join(n+"="+m.version(n) for n in '+repr(packages)+'))'
            try:
                check=sp.run([python,'-c',code],capture_output=True,text=True,timeout=8);result[family]=check.stdout.strip() if check.returncode==0 else 'Runtime package metadata incomplete; use explicit setup/repair'
            except (OSError,sp.TimeoutExpired):result[family]='Runtime metadata unavailable'
    result['backendScope']='NCNN: CPU or explicit Vulkan. ONNX and Demucs adapters: CPU. Native Whisper GPU requires a suitable user-supplied build.'
    return result


def worker_python():
    """Use an isolated Pillow-capable worker when the dashboard Python lacks it."""
    import importlib.util,sys,system_info
    if importlib.util.find_spec('PIL'):return sys.executable
    data=Path(os.getenv('XDG_DATA_HOME') or Path.home()/'.local/share')/'media-tools'
    for candidate in (system_info.ai_python(),str(data/'ai-stems/bin/python'),str(data/'scenes/bin/python')):
        if not Path(candidate).is_file():continue
        try:
            check=sp.run([candidate,'-c','import PIL'],capture_output=True,timeout=8)
            if check.returncode==0:return candidate
        except (OSError,sp.TimeoutExpired):continue
    raise ValueError('Optional Pillow runtime missing; install the isolated ONNX or stems runtime first (system Python is not modified)')
