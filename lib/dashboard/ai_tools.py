"""Local AI workspace adapter; optional downloads and inference use shared workers."""
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import uuid
import ai_models as models


def base_api(d,manager=None,pick=None):
    action=d['action']
    if action=='inspect':
        path=Path(d['path']).expanduser().resolve(strict=True)
        if not path.is_file():raise ValueError('Choose a regular media file')
        if path.suffix.lower() in ('.png','.jpg','.jpeg','.webp','.tif','.tiff'):
            try:
                from PIL import Image
                with Image.open(path) as image:return dict(kind='image',path=str(path),width=image.width,height=image.height,mode=image.mode)
            except ImportError:
                code='import json,sys;from PIL import Image;im=Image.open(sys.argv[1]);print(json.dumps(dict(width=im.width,height=im.height,mode=im.mode)))'
                info=json.loads(sp.check_output([models.worker_python(),'-c',code,str(path)],text=True,timeout=15));return dict(kind='image',path=str(path),**info)
        import video_common
        try:return dict(kind='media',**video_common.probe(path))
        except ValueError:
            import audio
            return dict(kind='media',path=str(path),**audio.inspect(path))
    if action=='models':return models.catalog()
    if action=='settings':
        if d.get('values') and manager and any(j['tool']=='ai' and j['status'] in ('queued','running') for j in manager.all()):raise ValueError('Finish or cancel AI jobs before changing runtime/model settings')
        return models.settings(d.get('values'))
    if action=='adopt':return models.adopt(d['key'],d['path'])
    if action=='uninstall':
        if manager and any(j['tool'] in ('ai','scenepack','background') and j['status'] in ('queued','running') for j in manager.all()):raise ValueError('Finish or cancel AI jobs before uninstalling a model')
        return models.uninstall(d['key'])
    if action=='verify':return dict(path=str(models.require(d['key'])),message='Pinned integrity checks passed')
    if action=='pick':return dict(path=pick('--getopenfilename',Path.home()))
    if action=='pick_folder':return dict(path=pick('--getexistingdirectory',Path.home()))
    if action=='model_install':
        if d.get('confirm') is not True:raise ValueError('Review model size/licence before installation')
        if d['key'] not in models.CATALOG:raise ValueError('Unknown model')
        return manager.submit('ai',dict(action=action,key=d['key'],confirm=True),models.home())
    raise ValueError('Unknown AI action')


def model_process(d,work,report):
    if d['action']=='model_install':return models.install(d['key'],d.get('confirm'),report)
    raise ValueError('Unknown AI worker action')


def result_path(key):
    import re
    if not re.fullmatch('[a-f0-9]{32}',key):raise ValueError('Invalid AI result ID')
    return models.home()/'results'/(key+'.json')


def load_result(key):return json.loads(result_path(key).read_text())


def published(data,result):
    key=data.get('task')
    if key:
        from video_tools import file_stamp
        original=data.get('path') or (load_result(data['id']).get('source') if data.get('action')=='mix' and data.get('id') else None)
        source=file_stamp(original) if original else None
        models.save(result_path(key),dict(result,source=original,sourceStamp=source,task=key))
        if result.get('checkpoint'):shutil.rmtree(models.home()/'checkpoints'/key,ignore_errors=True)
        for child in result.get('checkpointChildren',[]):
            if child.startswith(key+'-') and len(child)==len(key)+3:shutil.rmtree(models.home()/'checkpoints'/child,ignore_errors=True)


def queue(d,manager,pick):
    from media_settings import load_folders,check_folder
    action=d['action'];values=dict(d);values['task']=uuid.uuid4().hex
    for key in ('path',):
        if key in values:values[key]=str(Path(values[key]).expanduser().resolve(strict=True))
    if action in ('runtime_install','transcribe','caption_preview','audio_compare','media_preview'):folder=models.home()
    else:
        folders=load_folders();folder=d.get('folder') or folders['ai'] or folders['default']
        if not folder:folder=pick('--getexistingdirectory',Path.home())
        if not folder:raise ValueError('Choose an output folder')
        folder=Path(check_folder(folder)).resolve()
    if action=='runtime_install':
        if d.get('confirm') is not True or d.get('kind') not in ('captions','upscale','interpolate','stems','onnx','asr'):raise ValueError('Explicitly confirm a listed optional runtime installation')
    return manager.submit('ai',values,folder)



def api(d,manager=None,pick=None):
    action=d['action']
    if action=='caption_export':
        import ai_captions
        doc=ai_captions.load(d['id']);ai_captions.render(doc,d.get('format','srt'),d.get('options',{}));doc['captionExport']={k:d[k] for k in ('format','video','options') if k in d};models.save(ai_captions.project(doc['id']),doc)
    if action in ('runtime_install','transcribe','caption_preview','audio_compare','media_preview','caption_export','enhance','separate','mix','upscale_image','upscale_video','interpolate','background','restore_face','workflow'):
        return queue(d,manager,pick)
    if action=='estimate':
        import ai_pixels
        if d.get('operation') not in ('upscale_video','interpolate'):raise ValueError('Choose video upscaling or interpolation to estimate it')
        return ai_pixels.estimate(d)
    if action=='checkpoints':
        rows=[]
        for path in (models.home()/'checkpoints').glob('*'):
            if path.is_dir() and not path.is_symlink() and len(path.name)==32:
                progress=path/'progress.json';rows.append(dict(id=path.name,bytes=sum(p.stat().st_size for p in path.rglob('*') if p.is_file() and not p.is_symlink()),progress=json.loads(progress.read_text()) if progress.exists() else {}))
        return dict(checkpoints=rows)
    if action=='transcripts':
        return dict(projects=[{k:v for k,v in json.loads(path.read_text()).items() if k in ('id','language','revision','wordTiming')} for path in (models.home()/'transcripts').glob('*.json')])
    if action=='transcript':
        import ai_captions
        return ai_captions.load(d['id'])
    if action=='edit_transcript':
        import ai_captions
        return ai_captions.edit(d)
    if action=='results':
        return dict(results=[json.loads(p.read_text()) for p in sorted((models.home()/'results').glob('*.json'),key=lambda p:p.stat().st_mtime,reverse=True)][:100])
    if action=='preset':
        path=models.home()/'presets.json';presets=json.loads(path.read_text()) if path.exists() else {}
        if d.get('delete'):presets.pop(d['name'],None)
        elif d.get('values'):
            values={k:v for k,v in d['values'].items() if k not in ('path','paths','task','id','folder','confirm')};presets[str(d['name'])[:100]]=values
        models.save(path,presets);return dict(presets=presets)
    if action=='discard_checkpoint':
        result_path(d['id'])
        import fcntl
        with (models.home()/'active-inference.lock').open('a') as guard:
            try:fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:raise ValueError('Finish or cancel active inference before discarding checkpoints') from None
            for path in (models.home()/'checkpoints').glob(d['id']+'*'):
                if path.name==d['id'] or path.name.startswith(d['id']+'-'):shutil.rmtree(path,ignore_errors=True)
        return {}
    return base_api(d,manager,pick)



def execute(d,work,report):
    action=d['action']
    if action=='runtime_install':
        script=Path(__file__).resolve().parents[2]/'bin/media-tools-setup-ai'
        import tempfile
        with tempfile.TemporaryFile() as log:
            result=sp.run(['bash',str(script),d['kind']],stdout=log,stderr=log)
            log.seek(0,2);log.seek(max(0,log.tell()-4000));message=log.read().decode(errors='replace')
        if result.returncode:raise ValueError(message)
        return dict(output='',message=message)
    if action=='model_install':return model_process(d,work,report)
    prefs=models.settings()
    for key in ('OMP_NUM_THREADS','MKL_NUM_THREADS','OPENBLAS_NUM_THREADS'):os.environ[key]=str(prefs['threads'])
    os.environ['MEDIA_AI_THREADS']=str(prefs['threads'])
    if prefs['backend']=='cpu':os.environ['CUDA_VISIBLE_DEVICES']=''
    # Address-space cap is process-local; no system-wide limits are changed.
    import resource
    limit=prefs['memoryGiB']*1024**3
    current=resource.getrlimit(resource.RLIMIT_AS)[1]
    resource.setrlimit(resource.RLIMIT_AS,(min(limit,current) if current>0 else limit,current))
    import ai_captions,ai_audio,ai_pixels
    if action=='transcribe':return ai_captions.transcribe(d,work,report)
    if action=='caption_export':return ai_captions.export(d,work)
    if action=='media_preview':
        import hashlib,video_common
        record=load_result(d['id']);name=d['file']
        if name not in record.get('files',[]) or Path(name).name!=name:raise ValueError('Choose a registered completed media file')
        filename=d['id']+'-video-'+hashlib.sha256(name.encode()).hexdigest()[:8]+'.mp4';path=models.home()/'previews'/filename;path.parent.mkdir(exist_ok=True)
        if not path.exists():video_common.run(video_common.ffmpeg(['-i',Path(record['output'])/name,'-map','0:V:0','-map','0:a:0?','-vf','scale=min(1280\\,iw):-2','-c:v','libx264','-preset','veryfast','-crf','25','-c:a','aac','-b:a','128k',path]))
        record.setdefault('browserPreviews',{})[name]=filename;models.save(result_path(d['id']),record)
        return dict(output='',message='Browser proxy ready; refresh results. Full output remains unchanged.')
    if action=='audio_compare':
        import video_common
        record=load_result(d['id']);source=record.get('sourceStamp')
        if not source:raise ValueError('No original source registered for comparison')
        video_common.unchanged(source);path=models.home()/'previews'/(d['id']+'-original.m4a');path.parent.mkdir(exist_ok=True)
        if not path.exists():video_common.run(video_common.ffmpeg(['-i',source['path'],'-map','0:a:0','-c:a','aac','-b:a','128k',path]))
        record['originalPreview']=True;models.save(result_path(d['id']),record)
        return dict(output='',message='Original audio comparison preview ready; refresh results.')
    if action=='caption_preview':
        import studio
        doc=ai_captions.load(d['id']);source=doc['source']['path'];preview=models.home()/'previews'/(doc['id']+'.m4a');preview.parent.mkdir(exist_ok=True)
        if not preview.exists():
            import video_common
            video_common.run(video_common.ffmpeg(['-i',source,'-map','0:a:0','-ac','1','-ar','24000','-c:a','aac','-b:a','64k',preview]))
        waveform=studio.peaks(preview);models.save(preview.with_suffix('.json'),waveform)
        return dict(output='',message='Transcript waveform preview ready',preview=doc['id'])
    if action=='workflow':
        import ai_workflows
        return ai_workflows.run(d,work,report)
    if action=='restore_face':
        import system_info,video_common
        if d.get('acknowledgeGeneratedDetails') is not True:raise ValueError('Acknowledge that face restoration can invent details and change identity')
        folder=work/'Restored face';folder.mkdir();output=folder/'restored.png';model=models.require('gfpgan-face')/'face.onnx'
        video_common.run([system_info.ai_python(),Path(__file__).with_name('ai_face.py'),model,d['path'],output,d['faceBox'],str(d.get('faceBlend',.5)),str(prefs['threads'])])
        return dict(output=str(folder),files=[output.name],message='Generated face details can differ from the person. Manual aligned crop; inspect identity and edges before use.')
    if action=='enhance':return ai_audio.enhance(d,work,report)
    if action=='separate':return ai_audio.separate(d,work,report)
    if action=='mix':return ai_audio.mix(d,work,report)
    if action=='upscale_image':return ai_pixels.image_batch(d,work,report)
    if action in ('upscale_video','interpolate'):return ai_pixels.video(d,work,report)
    if action=='background':
        from server import images
        if d.get('model')=='birefnet':
            import system_info,video_common
            model=models.require('birefnet')/'birefnet.onnx';folder=work/'Foreground';folder.mkdir();output=folder/'foreground.png'
            video_common.run([system_info.ai_python(),Path(__file__).with_name('ai_segmentation.py'),model,d['path'],output,str(prefs['threads'])])
            return dict(output=str(folder),files=[output.name],message='Local BiRefNet foreground mask; review hair/edges before accepting.')
        folder=work/'Foreground';folder.mkdir();output=images.render('background',Path(d['path']),{},folder,report);return dict(output=str(folder),files=[Path(output).name],message='Existing local U²-Net background removal')
    raise ValueError('Unknown AI worker action')


def serve(request,endpoint):
    import re,mimetypes
    import video_common
    original=re.fullmatch('original/([a-f0-9]{32})',endpoint)
    if original:
        record=load_result(original[1]);stamp=record.get('sourceStamp')
        if not stamp:return request.send_error(404)
        video_common.unchanged(stamp);path=Path(stamp['path'])
        return video_common.serve_file(request,path,mimetypes.guess_type(path.name)[0] or 'application/octet-stream')
    match=re.fullmatch('result/([a-f0-9]{32})/([^/]+)',endpoint)
    if match:
        from urllib.parse import unquote
        record=load_result(match[1]);name=unquote(match[2])
        if name not in record.get('files',[]) or Path(name).name!=name:return request.send_error(404)
        path=Path(record['output'])/name
        return video_common.serve_file(request,path,mimetypes.guess_type(name)[0] or 'application/octet-stream')
    match=re.fullmatch(r'preview/([a-f0-9]{32})(-original|-video-[a-f0-9]{8})?\.(m4a|mp4|json)',endpoint)
    if match:
        path=models.home()/'previews'/(match[1]+(match[2] or '')+'.'+match[3])
        if path.is_file():return video_common.serve_file(request,path,'audio/mp4' if match[3]=='m4a' else 'video/mp4' if match[3]=='mp4' else 'application/json')
    return request.send_error(404)


_active_lock=None

def process(d,work,report):
    global _active_lock
    if d['action'] in ('model_install','runtime_install') or _active_lock is not None:return execute(d,work,report)
    import fcntl
    with (models.home()/'active-inference.lock').open('a') as guard:
        fcntl.flock(guard,fcntl.LOCK_EX)
        _active_lock=guard
        try:return execute(d,work,report)
        finally:_active_lock=None


_last_cleanup=0

def cleanup():
    global _last_cleanup
    import time
    now=time.time()
    if now-_last_cleanup<3600:return
    _last_cleanup=now
    for path in (models.home()/'previews').glob('*'):
        if path.is_file() and not path.is_symlink() and now-path.stat().st_mtime>7*86400:path.unlink()
