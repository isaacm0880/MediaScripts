"""Optional NCNN inference, alpha-aware images and bounded resumable video segments."""
import json
import math
from pathlib import Path
import shutil
import sqlite3
import time

import ai_models as models
import video_common as media


def upscale_image(source,target,key,options):
    from PIL import Image,ImageOps
    model=models.require(key);spec=models.CATALOG[key];prefs=models.settings()
    if spec['kind']!='upscale':raise ValueError('Choose an upscaling model')
    target=Path(target);stage=target.parent/('.image-'+target.stem);stage.mkdir(exist_ok=True)
    with Image.open(source) as original:
        if original.mode in ('I','F','I;16','I;16B','I;16L'):raise ValueError('This 8-bit AI image pipeline requires an explicitly converted RGB/RGBA image; high-bit-depth originals are not silently reduced')
        working=ImageOps.exif_transpose(original);image=working.convert('RGBA');size=image.size;alpha=image.getchannel('A');rgb=image.convert('RGB');icc=original.info.get('icc_profile')
        if icc:
            import io
            from PIL import ImageCms
            try:
                profile=ImageCms.ImageCmsProfile(io.BytesIO(icc));srgb=ImageCms.ImageCmsProfile(ImageCms.createProfile('sRGB'))
                rgb=ImageCms.profileToProfile(working if working.mode=='CMYK' else rgb,profile,srgb,outputMode='RGB');icc=srgb.tobytes()
            except Exception:raise ValueError('Could not safely convert the embedded image colour profile to sRGB') from None
        rgb.save(stage/'input.png')
    gpu=str(prefs['gpu']) if prefs['backend']=='vulkan' else '-1'
    command=[models.executable('upscale') if spec['runtime']!='ai-stems' else 'unused','-i',stage/'input.png','-o',stage/'output.png','-m',model,'-s','4','-t',str(prefs['tile']),'-g',gpu,'-j','1:'+str(prefs['threads'])+':1']
    if spec['runtime']=='ai-stems':
        import ai_audio
        command=[ai_audio.python(),Path(__file__).with_name('ai_esrgan.py'),model/spec['files'][0]['name'],stage/'input.png',stage/'output.png',str(prefs['tile']),str(prefs['threads'])]
    media.run(command)
    scale=float(options.get('scale',4));width=int(options.get('width') or round(size[0]*scale));height=int(options.get('height') or round(size[1]*scale))
    if scale not in (2,4) or min(width,height)<1 or width*height>200000000:raise ValueError('Choose 2x/4x or supported custom dimensions (maximum 200 MP)')
    with Image.open(stage/'output.png') as result:
        if result.size!=(size[0]*4,size[1]*4):raise ValueError('NCNN output has unexpected dimensions')
        result=result.convert('RGBA').resize((width,height),Image.Resampling.LANCZOS);result.putalpha(alpha.resize((width,height),Image.Resampling.LANCZOS));result.save(target,icc_profile=icc)
    shutil.rmtree(stage)


def image_batch(d,work,report):
    paths=d.get('paths') or [d['path']]
    if not isinstance(paths,list) or not 1<=len(paths)<=1000:raise ValueError('Select 1–1000 images')
    folder=work/'Upscaled images';folder.mkdir()
    for index,path in enumerate(paths):
        path=Path(path).expanduser().resolve(strict=True);name=media.safe_name(path.stem)+'.png';target=folder/name
        if target.exists():target=folder/(media.safe_name(path.stem)+f' ({index+1}).png')
        upscale_image(path,target,d['model'],d);report(100*(index+1)/len(paths))
    return dict(output=str(folder),files=[p.name for p in folder.iterdir()],message='Local NCNN upscaling. Original alpha preserved; generated details may differ from reality. 2x/custom output is resized from native 4x inference.')


def interpolate_pair(a,b,out,timestep,model):
    prefs=models.settings();gpu=str(prefs['gpu']) if prefs['backend']=='vulkan' else '-1'
    media.run([models.executable('interpolate'),'-0',a,'-1',b,'-o',out,'-m',model,'-s',str(timestep),'-g',gpu,'-j','1:'+str(prefs['threads'])+':1'])


def scene_change(a,b,threshold=.2):
    from PIL import Image,ImageChops,ImageStat
    with Image.open(a) as first,Image.open(b) as second:
        diff=ImageChops.difference(first.convert('RGB').resize((32,32)),second.convert('RGB').resize((32,32)))
        return sum(ImageStat.Stat(diff).mean)/(3*255)>threshold


def index(meta,checkpoint):
    import scenepack
    database=checkpoint/'frames.sqlite'
    state=checkpoint/'index.json'
    if database.exists() and state.exists():return json.loads(state.read_text())
    database.unlink(missing_ok=True)
    info=scenepack.index_source(dict(meta=meta),checkpoint);models.save(state,info);return info


def video(d,work,report):
    source=Path(d['path']).expanduser().resolve(strict=True);meta=media.probe(source);prefs=models.settings();key=d['task'];checkpoint=models.home()/'checkpoints'/key;checkpoint.mkdir(mode=0o700,parents=True,exist_ok=True)
    identity=checkpoint/'source.json'
    modelkey=d.get('model') if d['action']=='upscale_video' else 'rife-v4.6'
    fingerprint=dict(version=3,source=meta['stamp'],options={k:v for k,v in d.items() if k not in ('task','folder')},resources={k:prefs[k] for k in ('backend','threads','tile','segmentSeconds','gpu')},modelFiles=[f.get('sha256',f.get('gitsha1')) for f in models.CATALOG[modelkey]['files']])
    if identity.exists() and json.loads(identity.read_text())!=fingerprint:raise ValueError('Source/settings or pipeline version changed since checkpoint; start a new reviewed job')
    models.save(identity,fingerprint)
    video=meta['video']
    if video.get('color_primaries') not in (None,'unknown','reserved','bt709','bt470m','bt470bg','smpte170m','smpte240m'):raise ValueError('Wide-gamut/unsupported colour requires an explicitly reviewed SDR normalisation before this AI pipeline')
    if video.get('color_transfer') in ('smpte2084','arib-std-b67') or any(s.get('rotation',0)%360 for s in video.get('side_data_list',[])):raise ValueError('HDR/rotated sources require an explicitly reviewed normalisation before this 8-bit AI pipeline')
    model=models.require(modelkey)
    if d['action']=='interpolate':models.executable('interpolate')
    elif models.CATALOG[modelkey]['runtime']=='ai-stems':
        import ai_audio
        ai_audio.python()
    else:models.executable('upscale')
    info=index(meta,checkpoint);count=info['frameCount'];duration=info['timelineDuration'];fps=count/duration
    speed=float(d.get('speed',1));factor=float(d.get('factor',2));targetfps=float(d.get('fps') or fps*factor)/speed if d['action']=='interpolate' else fps
    if not .25<=speed<=4 or not 1<=factor<=4 or not 1<=targetfps<=240:raise ValueError('Unsupported speed or target frame rate')
    c=sqlite3.connect(checkpoint/'frames.sqlite');c.row_factory=sqlite3.Row
    nominal=1/fps
    variable=c.execute('SELECT count(*) FROM (SELECT t-lag(t) OVER(ORDER BY n) AS dt FROM frames) WHERE dt IS NOT NULL AND abs(dt-?)>?',(nominal,max(.0001,nominal*.02))).fetchone()[0]>0
    if d['action']=='interpolate' and variable:raise ValueError('Frame interpolation currently requires CFR input; use the existing CFR Workbench first')
    step=max(1,round(fps*prefs['segmentSeconds']))
    if d.get('preview'):count=min(count,max(1,round(fps*float(d.get('previewSeconds',2)))));duration=min(duration,count/fps)
    cuts=set()
    if d.get('sceneProject'):
        import scenepack
        doc=scenepack.load(d['sceneProject'])
        if doc['meta']['stamp']!=meta['stamp'] and (doc['meta']['stamp']!=d.get('sceneSourceStamp') or doc['meta'].get('frameCount')!=info['frameCount']):raise ValueError('Scene project refers to a different source version/frame layout')
        cuts={cut['frame'] for cut in doc['state']['cuts'] if cut['status']=='accepted'}
    started=time.monotonic();segments=[];globalframes=0
    for first in range(0,count,step):
        last=min(count,first+step);rows=c.execute('SELECT * FROM frames WHERE n>=? AND n<? ORDER BY n',(first,min(last+1,info['frameCount']))).fetchall()
        begin=rows[0]['t'];end=rows[last-first]['t'] if len(rows)>last-first else duration
        segment=checkpoint/f'segment-{first:09d}.mkv';receipt=segment.with_suffix('.json')
        if segment.exists() and receipt.exists():
            record=json.loads(receipt.read_text())
            if media.digest(segment)!=record['sha256']:raise ValueError('Completed segment changed; discard checkpoint explicitly')
            segments.append((segment,record['duration']));globalframes+=record['frames'];continue
        framefolder=checkpoint/'active-frames'
        if framefolder.exists():shutil.rmtree(framefolder)
        framefolder.mkdir()
        # At most one small segment plus the next interpolation boundary frame.
        seek=begin+info['firstPTS']-float(meta['format'].get('start_time',0))
        needed=last-first+(1 if d['action']=='interpolate' and last<info['frameCount'] else 0)
        multiplier=max(1,math.ceil(targetfps/fps)) if d['action']=='interpolate' else max(1,float(d.get('scale',4))**2)
        estimate=round(needed*int(video['width'])*int(video['height'])*8*(1+multiplier))
        if shutil.disk_usage(checkpoint).free<estimate+16*1024*1024:raise ValueError('Insufficient temporary storage for the next segment; completed segments retained')
        media.run(media.ffmpeg(['-ss',str(seek),'-i',source,'-map','0:V:0','-frames:v',str(needed),'-fps_mode','passthrough',framefolder/'input-%06d.png']))
        frames=sorted(framefolder.glob('input-*.png'))
        if len(frames)!=needed:raise ValueError('Decoded frame count changed; source/checkpoint retained for inspection')
        outputs=[]
        if d['action']=='upscale_video':
            for offset in range(last-first):
                out=framefolder/f'out-{offset:06d}.png';upscale_image(frames[offset],out,d['model'],d);outputs.append((out,rows[offset]['t']-begin))
            segmentduration=end-begin
        else:
            # Global sampling grid prevents extra/missing frames between segments.
            startout=math.ceil(begin*targetfps-1e-7);endout=math.ceil(end*targetfps-1e-7)
            for frame in range(startout,endout):
                at=frame/targetfps;position=max(0,min(last-first-1,int((at-begin)*fps+1e-7)));a=frames[position];b=frames[min(position+1,len(frames)-1)];blend=max(0,min(1,(at-rows[position]['t'])*fps));out=framefolder/f'out-{frame:09d}.png'
                if blend<1e-5 or a==b or first+position+1 in cuts or scene_change(a,b,float(d.get('cutThreshold',.2))):shutil.copyfile(a,out)
                else:interpolate_pair(a,b,out,blend,model)
                outputs.append((out,(frame-startout)/targetfps))
            segmentduration=len(outputs)/targetfps
        listing=framefolder/'frames.txt'
        with listing.open('w') as listingfile:
            for i,(path,at) in enumerate(outputs):
                nexttime=outputs[i+1][1] if i+1<len(outputs) else segmentduration
                listingfile.write(f"file '{path.name}'\noption framerate 1000000\nduration {max(.000001,nexttime-at):.9f}\n")
        if not outputs:raise ValueError('No output frames for this segment')
        encoder=d.get('encoder','h264');codec={'h264':'libx264','hevc':'libx265','ffv1':'ffv1'}.get(encoder)
        if not codec:raise ValueError('Choose H.264, HEVC or FFV1')
        quality=int(d.get('quality',18))
        if not 0<=quality<=40:raise ValueError('Quality must be 0–40')
        args=['-f','concat','-safe','0','-i',listing,'-frames:v',str(len(outputs)),'-c:v',codec,'-pix_fmt','yuv420p']
        if not variable or d['action']=='interpolate':args+=['-fps_mode','cfr','-r',str(targetfps if d['action']=='interpolate' else fps)]
        else:args+=['-bf','0','-fps_mode','vfr','-enc_time_base','1:1000000','-bsf:v',f'setts=duration={max(.000001,segmentduration-outputs[-1][1])}/TB']
        if encoder!='ffv1':args+=['-crf',str(quality)]
        for field,option in [('color_space','-colorspace'),('color_transfer','-color_trc'),('color_primaries','-color_primaries')]:
            if video.get(field) not in (None,'unknown','reserved'):args+=[option,video[field]]
        temporary=segment.with_name(segment.stem+'.pending.mkv');temporary.unlink(missing_ok=True);media.run(media.ffmpeg([*args,temporary]));media.decode(temporary,expected_frames=len(outputs));temporary.replace(segment)
        record=dict(sha256=media.digest(segment),duration=segmentduration,frames=len(outputs));models.save(receipt,record);segments.append((segment,segmentduration));globalframes+=len(outputs);shutil.rmtree(framefolder)
        completed=(last/count);report(min(95,completed*95));models.save(checkpoint/'progress.json',dict(percent=completed*100,estimatedSecondsRemaining=(time.monotonic()-started)*(1-completed)/max(.001,completed),temporarySegmentBytes=estimate,frames=globalframes))
    c.close();concat=checkpoint/'segments.txt'
    with concat.open('w') as f:
        for segment,length in segments:f.write(f"file '{segment.name}'\nduration {length:.9f}\n")
    stitched=checkpoint/'stitched.mkv';stitched.unlink(missing_ok=True)
    media.run(media.ffmpeg(['-f','concat','-safe','0','-i',concat,'-c','copy',stitched]))
    folder=work/('AI preview' if d.get('preview') else 'AI video');folder.mkdir();output=folder/'processed.mkv'
    args=['-i',stitched,'-i',source,'-map','0:V:0','-map','1:a?','-map_metadata','1','-map_chapters','1','-c','copy']
    args+=['-map','1:s?','-t',str(duration),output];media.run(media.ffmpeg(args));media.decode(output,expected_frames=globalframes)
    if speed!=1:
        import video_tools
        pitch=0 if d.get('preservePitch',True) else 12*math.log2(speed)
        plan=video_tools.review(dict(path=str(output),operation='speed',options={'speed':speed,'pitch':pitch}))
        speedwork=work/'speed';speedwork.mkdir();changed=video_tools.process(dict(id=plan['id']),speedwork,report)
        processed=next(p for p in Path(changed['output']).iterdir() if p.suffix=='.mkv');output.unlink();shutil.move(processed,output)
    files=[output.name]
    if d.get('preview'):
        proxy=folder/'preview.mp4';media.run(media.ffmpeg(['-i',output,'-map','0:V:0','-map','0:a:0?','-vf','scale=min(1280\\,iw):-2','-c:v','libx264','-preset','veryfast','-crf','24','-c:a','aac','-b:a','128k',proxy]));files.append(proxy.name)
    import hashlib
    benchmark=dict(operation=d['action'],model=d.get('model'),sourceWidth=video['width'],sourceHeight=video['height'],backend=prefs['backend'],threads=prefs['threads'],tile=prefs['tile'],outputWidth=int(d.get('width') or video['width']*(float(d.get('scale',2)) if d['action']=='upscale_video' else 1)),outputHeight=int(d.get('height') or video['height']*(float(d.get('scale',2)) if d['action']=='upscale_video' else 1)),framesPerSecond=globalframes/max(.001,time.monotonic()-started),created=time.time())
    models.save(models.home()/'benchmarks'/(hashlib.sha256(json.dumps(benchmark,sort_keys=True).encode()).hexdigest()+'.json'),benchmark)
    report(100)
    return dict(output=str(folder),files=files,message='Local AI video complete. Verified inference frames: '+str(globalframes)+('. Playback speed uses the existing Workbench: primary A/V re-encoded, extra audio/subtitles omitted; original unchanged.' if speed!=1 else '. SDR colour metadata and original audio/subtitle streams copied; inspect subjective quality/sync.'),checkpoint=key)


def estimate(d):
    meta=media.probe(d['path']);prefs=models.settings();fps=eval_rate(meta['video'].get('avg_frame_rate','0/1'));frames=round(meta['duration']*fps)
    width=int(d.get('width') or meta['video']['width']*float(d.get('scale',2)));height=int(d.get('height') or meta['video']['height']*float(d.get('scale',2)))
    if d['operation']=='interpolate':width=meta['video']['width'];height=meta['video']['height'];frames=round(meta['duration']*float(d.get('fps') or fps*float(d.get('factor',2)))/float(d.get('speed',1)))
    active=max(1,round(prefs['segmentSeconds']*max(fps,float(d.get('fps') or fps))))
    temporary=round(active*(meta['video']['width']*meta['video']['height']+width*height)*8)
    matches=[]
    for path in (models.home()/'benchmarks').glob('*.json'):
        record=json.loads(path.read_text())
        if record.get('operation')==d['operation'] and record.get('model')==d.get('model') and record.get('sourceWidth')==meta['video']['width'] and record.get('sourceHeight')==meta['video']['height'] and record.get('backend')==prefs['backend'] and record.get('threads')==prefs['threads'] and record.get('tile')==prefs['tile'] and record.get('outputWidth')==width and record.get('outputHeight')==height:matches.append(record)
    match=sorted(matches,key=lambda r:r['created'],reverse=True)[0] if matches else None
    return dict(frames=frames,width=width,height=height,estimatedActiveFrameStorageBytes=temporary,estimatedSeconds=frames/match['framesPerSecond'] if match else None,explanation='Rough extrapolation from a matching local preview/job; storage estimate excludes compressed output and runtime/model caches.' if match else 'Processing time is unknown until a matching short inference preview is measured. Storage is a conservative active-frame estimate, excluding final output.')


def eval_rate(value):
    from fractions import Fraction
    try:return float(Fraction(value))
    except (ValueError,ZeroDivisionError):raise ValueError('Source frame rate is unavailable') from None
