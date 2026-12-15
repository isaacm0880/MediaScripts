"""Real yt-dlp transfers, bounded local FFmpeg processing and durable download tasks."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import time
import uuid

import downloader as store
import download_formats as formats
import download_security as security
import video_common as media


def create(entry_id,values,folder):
    item=store.entry(entry_id)
    if item.get('unavailable'):raise ValueError('This playlist entry is unavailable')
    options=store.clean_options(values,store.settings())
    if item.get('ready'):formats.preview(item,options)
    folder=Path(folder).expanduser().resolve(strict=True)
    if not folder.is_dir() or not os.access(folder,os.W_OK):raise ValueError('Choose a writable download folder')
    key=uuid.uuid4().hex
    task=dict(id=key,entry=entry_id,options=options,folder=str(folder),created=time.time())
    store.put('tasks',key,task)
    return key


def probe(path):
    return json.loads(sp.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(path)],stderr=sp.PIPE))


def transform(source,bundle,info,o,plan,report):
    """Local-only processing. No remote protocols or shell commands reach FFmpeg."""
    data=probe(source);streams=data['streams'];duration=float(data['format'].get('duration') or info.get('duration') or 0)
    start=o['start'];end=o['end'] or duration
    if end>duration+.1 or start>=duration:raise ValueError('Requested time range is outside this media')
    chapters=info.get('chapters') or []
    if any(n>=len(chapters) for n in o['chapters']):raise ValueError('Selected chapters no longer exist')
    ranges=[(start,end,'')]
    if o['splitChapters'] or o['chapters']:
        if not chapters:raise ValueError('This media has no chapters')
        chosen=o['chapters'] or list(range(len(chapters)))
        ranges=[]
        for index in chosen:
            chapter=chapters[index];a=max(start,float(chapter['start_time']));b=min(end,float(chapter.get('end_time') or duration))
            if b>a:ranges.append((a,b,f' - {index+1:03d} '+formats.safe(chapter.get('title') or 'Chapter')))
        if not ranges:raise ValueError('No selected chapters overlap the requested range')
    ext=o['audioFormat'] if o['mode']=='audio' and o['audioFormat']!='original' else (source.suffix[1:] if o['container']=='original' or o['mode']=='audio' else o['container'])
    # Raw AAC is represented by its explicit ADTS extension; M4A is an MP4 mux.
    paths=[]
    for a,b,suffix in ranges:
        name=bundle.name+suffix+'.'+ext;target=bundle/name
        args=['-protocol_whitelist','file,pipe,crypto,data','-i',source]
        cutting=bool(a or abs(b-duration)>.05)
        if cutting:args+=['-ss',str(a),'-t',str(b-a)]
        if o['mode']=='audio':args+=['-map','0:a:0']
        elif o['mode']=='videoOnly':args+=['-map','0:V:0']
        else:args+=['-map','0:V:0','-map','0:a?']
        picture=0 if o['mode']=='audio' else 1
        if ext not in ('wav','aac','opus','webm'):
            for stream in streams:
                if stream.get('disposition',{}).get('attached_pic'):
                    args+=['-map','0:'+str(stream['index']),'-disposition:v:'+str(picture),'attached_pic'];picture+=1
        if ext=='mkv':args+=['-map','0:t?']
        if o['embedSubtitles'] and o['mode']!='audio':args+=['-map','0:s?']
        args+=['-map_metadata','0','-map_chapters','0' if o['embedChapters'] and not cutting else '-1','-c','copy']
        acodec=formats.codec(next((s.get('codec_name') for s in streams if s['codec_type']=='audio'),None))
        targetcodec={'m4a':'aac','wav':'pcm','aac':'aac'}.get(ext,ext)
        audioencode=o['mode']=='audio' and (targetcodec!=acodec or o['audioBitrate'] or o['sampleRate'] or o['channels']) and o['audioFormat']!='original'
        if o['mode']=='audio' and (o['sampleRate'] or o['channels'] or o['audioBitrate']) and o['audioFormat']=='original':raise ValueError('Choose an explicit audio output format to change bitrate, sample rate or channels')
        if audioencode or cutting or o['convert']:
            if o['mode']!='audio':
                codec={'h264':'libx264','hevc':'libx265','av1':'libsvtav1','vp9':'libvpx-vp9','vp8':'libvpx'}.get(o['videoCodec'],'libvpx-vp9' if ext=='webm' else 'libx264')
                args+=['-c:v:0',codec,'-crf','20']
            if o['mode']!='videoOnly':
                encoder={'mp3':'libmp3lame','flac':'flac','wav':'pcm_s16le','aac':'aac','m4a':'aac','opus':'libopus'}.get(ext,'libopus' if ext=='webm' else 'aac')
                args+=['-c:a',encoder]
                if o['audioBitrate'] and encoder not in ('flac','pcm_s16le'):args+=['-b:a',str(o['audioBitrate'])+'k']
                if o['sampleRate']:args+=['-ar',str(o['sampleRate'])]
                if o['channels']:args+=['-ac',str(o['channels'])]
        if o['embedSubtitles'] and ext in ('mp4','m4a','mov'):args+=['-c:s','mov_text']
        if ext in ('mp4','m4a','mov'):args+=['-movflags','+faststart']
        report(dict(stage='post-processing',percent=98))
        media.run(media.ffmpeg([*args,target]))
        check=probe(target)
        if not any(s['codec_type'] in ('video','audio') for s in check['streams']):raise ValueError('Downloaded output contains no usable media streams')
        if o['mode']=='video' and not any(s['codec_type']=='audio' for s in check['streams']):raise ValueError('Requested video with audio contains no audio; original download retained for recovery')
        # Fully decode finished outputs before publication; bounded subprocess memory.
        media.run(['ffmpeg','-nostdin','-v','error','-xerror','-protocol_whitelist','file,pipe,crypto,data','-i',target,'-map','0:V?','-map','0:a?','-f','null','-'])
        paths.append(target)
    return paths


def process(d,work,report):
    if d['action']=='analyse':return store.analyse(d,work,report)
    if d['action']=='update':
        script=Path(__file__).resolve().parents[2]/'bin/media-tools-setup-downloader'
        result=sp.run(['bash',str(script)],capture_output=True,text=True)
        if result.returncode:raise ValueError(security.redact(result.stderr[-3000:]))
        return dict(output='',message=result.stdout[-2000:])
    task=store.get('tasks',d['id']);o=task['options'];item=store.entry(task['entry']);record=store.get_source(item['source'])
    auth,fds,secrets=store.auth_options(record);logger=store.Logger(d['id'],secrets)
    raw=work/'transfer';raw.mkdir(mode=0o700,exist_ok=True)
    manifest=work/'completed.json'
    if manifest.exists():
        result=json.loads(manifest.read_text())
        if Path(result['output']).is_dir():return result
    last=[0];archive_lock=None
    def progress(p):
        now=time.monotonic()
        if now-last[0]<.3 and p['status']!='finished':return
        last[0]=now;total=p.get('total_bytes') or p.get('total_bytes_estimate') or 0;done=p.get('downloaded_bytes') or 0
        report(dict(stage='downloading' if p['status']=='downloading' else 'merging',percent=min(95,95*done/total) if total else 0,speed=p.get('speed'),eta=p.get('eta'),downloaded=done,total=total))
    def post(p):report(dict(stage='merging' if 'Merger' in p.get('postprocessor','') else 'post-processing',percent=96))
    try:
        with security.guarded_ydl({**store.base_options(logger),**auth,'noplaylist':True}) as ydl:
            info=ydl.extract_info(record['url'],download=False)
            if not info or info.get('_type') in ('playlist','multi_video'):raise ValueError('Select individual playlist entries before downloading')
            public=store.public_info(info);public.update(id=item['id'],mediaId=str(info.get('id') or item['mediaId']),playlist=item.get('playlist'),position=item.get('position'))
            plan=formats.preview(public,o)
            available=set(public['subtitles']) | (set(public['automatic_captions']) if o['autoSubtitles'] else set())
            if set(o['subtitles'])-available:raise ValueError('Requested subtitle language is unavailable; review this entry again')
            if o['embedThumbnail'] and not info.get('thumbnail') and not info.get('thumbnails'):raise ValueError('This entry has no downloadable thumbnail')
            archivekey=hashlib.sha256(json.dumps([info.get('extractor_key'),info.get('id'),{k:v for k,v in o.items() if k not in ('credential','notify','ignoreArchive','maxConcurrent','historyDays','removeCompletedHours','rateLimit','connections','aria2','preventSuspend','archive')}],sort_keys=True).encode()).hexdigest()
            if o['archive']:
                import fcntl
                locks=store.home()/'archive-locks';locks.mkdir(mode=0o700,exist_ok=True)
                archive_lock=(locks/archivekey).open('a');fcntl.flock(archive_lock,fcntl.LOCK_EX)
            with store.db() as c:archived=c.execute('SELECT record FROM archive WHERE key=?',(archivekey,)).fetchone()
            if archived and o['archive'] and not o['ignoreArchive']:
                previous=json.loads(archived[0]);files=previous.get('files',[])
                if previous.get('pending')!=d['id'] and previous.get('pending') and Path(previous.get('bundle','')).is_dir():return dict(output='',message='Another matching item is verified and awaiting publication; no duplicate transfer started.',archive=True)
                if files and all(Path(f).is_file() for f in files):return dict(output='',message='Already downloaded with these options (archive).',archive=True,files=files)
            chosenids={str(f['format_id']) for f in plan['formats']}
            for f in info.get('formats') or [info]:
                if str(f.get('format_id')) in chosenids:
                    if f.get('protocol','https') not in ('http','https','m3u8_native','m3u8','http_dash_segments'):raise ValueError('This format requires an external network downloader; choose an HTTP/native HLS/DASH format')
                    if f.get('url'):security.check_url(f['url'])
            if o['aria2'] and not shutil.which('aria2c'):raise ValueError('Install aria2c or disable the optional external downloader')
            if o['aria2'] and record.get('credential'):raise ValueError('Credential profiles use native yt-dlp; disable aria2c for authorised content')
            pps=[]
            if o['sponsorCategories']:
                pps.append(dict(key='SponsorBlock',categories=o['sponsorCategories']))
                pps.append(dict(key='ModifyChapters',remove_sponsor_segments=o['sponsorCategories'] if o['sponsorAction']=='remove' else [],force_keyframes=o['sponsorAction']=='remove'))
            if o['metadata'] or o['embedChapters']:pps.append(dict(key='FFmpegMetadata',add_metadata=o['metadata'],add_chapters=o['embedChapters'],add_infojson=False))
            if o['embedSubtitles']:pps.append(dict(key='FFmpegEmbedSubtitle',already_have_subtitle=True))
            if o['embedThumbnail']:pps.append(dict(key='EmbedThumbnail',already_have_thumbnail=True))
            # Metadata must not contain signed URL queries or credentials.
            info['webpage_url']=security.display_url(info.get('webpage_url') or record['url']);info.pop('original_url',None)
            ydl.params.update(skip_download=False,format=plan['format'],outtmpl={'default':str(raw/'source.%(ext)s')},overwrites=False,continuedl=True,nopart=False,keepvideo=False,merge_output_format='mkv',allow_multiple_audio_streams=True,writethumbnail=o['saveThumbnail'] or o['embedThumbnail'],writesubtitles=bool(o['subtitles']),writeautomaticsub=o['autoSubtitles'],subtitleslangs=o['subtitles'],subtitlesformat='srt/vtt/best',writedescription=False,writeinfojson=False,ratelimit=o['rateLimit'] or None,concurrent_fragment_downloads=o['connections'],progress_hooks=[progress],postprocessor_hooks=[post],postprocessors=[])
            ydl.add_progress_hook(progress);ydl.add_postprocessor_hook(post)
            for pp in pps:
                from yt_dlp.postprocessor import get_postprocessor
                pp=pp.copy();name=pp.pop('key');ydl.add_post_processor(get_postprocessor(name)(ydl,**pp))
            if o['aria2']:
                from download_proxy import proxy
                # Keep even transient site cookies in RAM; child can read this
                # worker's memfd via proc, without inheriting descriptor numbers.
                fd=os.memfd_create('aria-cookies',os.MFD_CLOEXEC);fds.append(fd)
                ydl.cookiejar.filename=f'/proc/{os.getpid()}/fd/{fd}'
                for key in list(os.environ):
                    if key.lower() in ('http_proxy','https_proxy','all_proxy','no_proxy'):os.environ.pop(key)
                with proxy() as endpoint:
                    ydl.params.update(external_downloader={'http':'aria2c','https':'aria2c'},external_downloader_args={'aria2c':['--all-proxy='+endpoint,'--no-proxy=','--no-netrc=true','--max-connection-per-server='+str(o['connections']),'--split='+str(o['connections']),'--enable-mmap=false']})
                    result=ydl.process_ie_result(info,download=True)
            else:result=ydl.process_ie_result(info,download=True)
            candidates=[Path(v.get('filepath','')) for v in result.get('requested_downloads') or []]
            candidates+=[Path(result.get('filepath') or result.get('_filename') or '')]
            source=next((p for p in candidates if p.is_file() and p.parent==raw),None)
            if source is None:
                for p in sorted(raw.glob('source.*')):
                    if p.suffix.lower() in ('.part','.ytdl','.jpg','.png','.webp','.vtt','.srt','.json'):continue
                    try:probe(p);source=p;break
                    except (ValueError,sp.CalledProcessError):continue
            if source is None:raise ValueError('yt-dlp did not produce a complete media file')
        relative=Path(plan['filename']);parent=work/'ready'
        # One atomic bundle holds media plus its sidecars, preventing partial publication.
        bundle=parent/relative.name
        if parent.exists():shutil.rmtree(parent)
        bundle.mkdir(parents=True,mode=0o700)
        outputs=transform(source,bundle,info,o,plan,report)
        for sidecar in raw.glob('source.*'):
            if sidecar==source or sidecar.suffix.lower() not in ('.srt','.vtt','.ass','.jpg','.jpeg','.png','.webp'):continue
            if sidecar.suffix.lower() in ('.jpg','.jpeg','.png','.webp') and not o['saveThumbnail']:continue
            dest=bundle/(bundle.name+sidecar.name[len('source'):]);shutil.copyfile(sidecar,dest);outputs.append(dest)
        if o['description']:
            p=bundle/(bundle.name+'.description.txt');p.write_text(str(info.get('description') or ''),encoding='utf8');outputs.append(p)
        if o['infoJSON']:
            p=bundle/(bundle.name+'.info.json');p.write_text(json.dumps(public,ensure_ascii=False,indent=2),encoding='utf8');outputs.append(p)
        if o['uploadTime'] and info.get('timestamp'):
            for p in outputs:os.utime(p,(info['timestamp'],info['timestamp']))
        workflow_outputs=workflow(outputs,o['workflow'],work,report)
        for p in workflow_outputs:
            target=bundle/p.name
            if target.exists():raise ValueError('Workflow output name conflicts with another output')
            shutil.copyfile(p,target);outputs.append(target)
        # Flush all files and the directory before parent queue's atomic rename.
        for p in outputs:
            with p.open('rb') as f:os.fsync(f.fileno())
        fd=os.open(bundle,os.O_DIRECTORY);os.fsync(fd);os.close(fd)
        # Nested user template folders are made only inside the verified destination.
        task.update(relativeParent=str(relative.parent),archiveKey=archivekey,postMusic=o['postMusic']);store.put('tasks',d['id'],task)
        result=dict(output=str(bundle),files=[p.name for p in outputs],message='Download verified. '+ ' '.join(plan['explanation']),relativeParent=str(relative.parent),downloadTask=d['id'])
        manifest.write_text(json.dumps(result))
        if o['archive']:
            with store.db() as c:c.execute('INSERT OR REPLACE INTO archive VALUES (?,?)',(archivekey,json.dumps(dict(pending=d['id'],bundle=str(bundle),created=time.time()))))
        return result
    except Exception as exc:raise ValueError(security.redact(exc,secrets)) from None
    finally:
        if archive_lock:archive_lock.close()
        for fd in fds:os.close(fd)


def workflow(paths,steps,work,report):
    """Reuse existing tool builders; originals remain in the completed bundle."""
    results=[];source=next((p for p in paths if p.suffix.lower() in ('.mkv','.mp4','.mov','.webm')),None)
    for index,step in enumerate(steps):
        tool=step['tool'];options=step.get('options',{})
        if tool=='ai':
            import ai_tools
            stage=work/('ai-workflow-'+str(index));stage.mkdir(exist_ok=True)
            result=ai_tools.process({**options,'path':str(source),'task':uuid.uuid4().hex},stage,lambda n:report(dict(stage='AI workflow',percent=99)))
            candidates=[p for p in Path(result['output']).iterdir() if p.suffix.lower() in ('.mkv','.mp4','.mov','.webm','.wav','.flac')]
            if not candidates:raise ValueError('AI workflow produced no media')
            results.extend(candidates);source=candidates[-1];continue
        if tool=='music':continue  # Indexed after publication, scoped to this new bundle.
        if source is None:raise ValueError('This workflow requires video')
        folder=work/('workflow-'+str(index));folder.mkdir(exist_ok=True)
        if tool=='resolve':
            import sys
            sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'frameconvert'))
            import resolve_options
            meta=media.probe(source);ext,args,_=resolve_options.build(source,{'tracks':[s for s in meta['streams'] if s['codec_type']=='audio']},{**dict(container='mov',video='copy',audio='pcm_s16le',track='all',sample='48000',stereo=False,subs=False),**options})
            out=folder/(source.stem+' - Resolve.'+ext);media.run(media.ffmpeg([*args,out]));results.append(out);source=out
        elif tool=='crop':
            from server import apps
            app=apps['crop'];analysis=app.process(dict(action='analyse',path=str(source)),'downloader',folder,lambda n:report(dict(stage='workflow',percent=99)))
            # Framecut's backend provides its real analyser/exporter; no guessed crop.
            if analysis.get('status')=='NONE':continue
            if analysis.get('status')!='VALIDATED' or not analysis.get('crop'):raise ValueError('Framecut did not return a validated crop; original download retained')
            result=app.process({**dict(action='export',path=str(source),crop=analysis['crop'],encoder='x264',container='mkv',quality=18),**options},'downloader',folder,lambda n:report(dict(stage='workflow',percent=99)))
            source=Path(result['output']);results.append(source)
        elif tool=='video':
            import video_tools
            plan=video_tools.review(dict(path=str(source),operation=options.get('operation','proxy'),options=options.get('options',{})))
            result=video_tools.process(dict(action='export',id=plan['id'],confirm=True),folder,lambda n:report(dict(stage='workflow',percent=99)))
            candidates=[p for p in Path(result['output']).iterdir() if p.suffix.lower() in ('.mkv','.mp4','.mov','.webm')]
            if not candidates:raise ValueError('Workflow produced no media')
            results.extend(candidates);source=candidates[0]
    return results


def published(task_id,output,files):
    task=store.get('tasks',task_id);o=task['options']
    paths=[str(Path(output)/p) for p in files]
    task.update(output=output,files=paths,completed=time.time());store.put('tasks',task_id,task)
    if o['archive']:
        with store.db() as c:c.execute('INSERT OR REPLACE INTO archive VALUES (?,?)',(task['archiveKey'],json.dumps(dict(files=paths,created=time.time()))))
    if o['postMusic']:
        import music
        music.scan(output)  # Only this newly published private bundle, never its parent.
    if o['notify'] and shutil.which('notify-send'):sp.Popen(['notify-send','MediaScripts Downloader','Download complete: '+Path(output).name],stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.DEVNULL)
