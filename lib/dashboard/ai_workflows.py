"""Sequential local processing recipes; all inputs descend from one explicit source."""
import copy
import json
from pathlib import Path
import shutil
import ai_models as models
import video_common as media

ALLOWED={'transcribe','separate','enhance','upscale_image','upscale_video','interpolate','background','restore_face','caption_export','resolve'}


def run(d,work,report):
    import ai_tools
    steps=d.get('steps')
    if not isinstance(steps,list) or not 1<=len(steps)<=8:raise ValueError('A workflow needs 1–8 processing steps')
    for step in steps:
        if not isinstance(step,dict) or step.get('action') not in ALLOWED or set(step)&{'path','paths','task','id','folder','steps'}:raise ValueError('Unsupported workflow step or external input override')
    source=Path(d['path']).expanduser().resolve(strict=True);original=source;project=None;bundle=work/'AI workflow';bundle.mkdir();outputs=[];checkpoints=[]
    from video_tools import file_stamp
    cache=models.home()/'checkpoints'/d['task'];cache.mkdir(parents=True,exist_ok=True)
    recipe=dict(version=2,resources={k:models.settings()[k] for k in ('backend','threads','tile','segmentSeconds','gpu')},source=file_stamp(source),steps=steps,preview=bool(d.get('preview')),previewSeconds=d.get('previewSeconds',2))
    fingerprints={}
    defaults={'separate':'demucs-mdx','enhance':'rnnoise-speech','interpolate':'rife-v4.6','restore_face':'gfpgan-face'}
    for step in steps:
        key=step.get('model') or defaults.get(step['action'])
        if key in models.CATALOG:fingerprints[key]=[f.get('sha256',f.get('gitsha1')) for f in models.CATALOG[key]['files']]
        elif step['action']=='background':
            import system_info
            legacy=system_info.model()
            if legacy:
                stat=legacy.stat();fingerprints['legacy-u2net']=[stat.st_dev,stat.st_ino,stat.st_size,stat.st_mtime_ns]
    recipe['models']=fingerprints
    recipefile=cache/'workflow.json'
    if recipefile.exists() and json.loads(recipefile.read_text())!=recipe:raise ValueError('Workflow source/settings changed; start a new reviewed workflow')
    models.save(recipefile,recipe)
    for index,originalstep in enumerate(steps):
        step=copy.deepcopy(originalstep);choice=step.pop('sourceStem',None);stage=cache/f'stage-{index:02d}';receipt=cache/f'result-{index:02d}.json';step.update(path=str(source),task=d['task']+f'-{index:02d}')
        if step.get('sceneProject'):step['sceneSourceStamp']=recipe['source']['stamp']
        if d.get('preview') and step['action'] in ('upscale_video','interpolate'):step.update(preview=True,previewSeconds=d.get('previewSeconds',2))
        if step['action']=='caption_export':
            if not project:raise ValueError('A caption export step must follow transcription')
            step['id']=project
        def progress(value):report(100*(index+float(value)/100)/len(steps))
        if receipt.exists():
            saved=json.loads(receipt.read_text());result=saved['result']
            for filename,digest in saved.get('hashes',{}).items():
                if not Path(filename).is_file() or media.digest(filename)!=digest:raise ValueError('Completed workflow output changed; inspect before resuming')
        else:
            if stage.exists():shutil.rmtree(stage)
            stage.mkdir()
            if step['action']=='resolve':
                import sys
                sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'frameconvert'))
                import resolve_options
                meta=media.probe(source);ext,args,_=resolve_options.build(source,{'tracks':[s for s in meta['streams'] if s['codec_type']=='audio']},{'container':'mov','video':'copy','audio':'pcm_s16le','track':'all','sample':'48000','stereo':False,'subs':False})
                folder=stage/'Resolve';folder.mkdir();out=folder/('Resolve.'+ext);media.run(media.ffmpeg([*args,out]));media.decode(out);result=dict(output=str(folder),files=[out.name])
            else:result=ai_tools.process(step,stage,progress)
            hashes={str(path):media.digest(path) for path in Path(result['output']).iterdir() if path.is_file()} if result.get('output') else {}
            models.save(receipt,dict(result=result,hashes=hashes))
        if result.get('project'):
            project=result['project']
            import ai_captions
            doc=ai_captions.load(project);doc['source']=file_stamp(original);doc['analysisInput']='Workflow processed audio';models.save(ai_captions.project(project),doc)
        if result.get('checkpoint'):checkpoints.append(step['task'])
        if result.get('output'):
            folder=Path(result['output']);files=result.get('files') or [p.name for p in folder.iterdir() if p.is_file()]
            for name in files:
                path=folder/name
                if Path(name).name!=name or not path.is_file():raise ValueError('Unexpected workflow output')
                target=bundle/(f'{index+1:02d} - '+name);shutil.copyfile(path,target);outputs.append(target.name)
            if choice:
                if choice not in ('vocals','drums','bass','other','instrumental'):raise ValueError('Choose a known source stem')
                selected=folder/(choice+'.wav')
                if not selected.is_file():raise ValueError('The chosen stem was not produced')
                source=selected
            else:
                source=next((folder/name for name in files if Path(name).suffix.lower() in ('.mkv','.mp4','.mov','.webm','.wav','.flac','.m4a','.png')),source)
        progress(100)
    if not outputs:raise ValueError('Workflow produced no file exports; add a caption-export or media step')
    return dict(output=str(bundle),files=outputs,checkpoint=d['task'],checkpointChildren=checkpoints,project=project,message='Reviewed local workflow complete. All stage exports retained; source unchanged.')
