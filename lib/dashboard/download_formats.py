"""Deterministic format selection and portable, constrained filename templates."""
import re
import string
from pathlib import PurePosixPath

FIELDS={'title','id','uploader','upload_date','playlist','playlist_index','number'}


def safe(value):
    return re.sub(r'[\x00-\x1f<>:"/\\|?*]', '_',str(value or 'Unknown')).strip(' .')[:160] or 'Unknown'


def filename(info,options,playlist=False):
    template=options['playlistTemplate' if playlist else 'template']
    if not isinstance(template,str) or not template or len(template)>500:raise ValueError('Enter a filename template (maximum 500 characters)')
    values={k:info.get(k) or 'Unknown' for k in FIELDS}
    values['id']=info.get('mediaId') or info.get('id') or 'Unknown'
    values['number']=values['playlist_index']=int(info.get('position') or info.get('playlist_index') or 1)
    for _,field,spec,conversion in string.Formatter().parse(template):
        if field is None:continue
        if field not in FIELDS or conversion or (spec and (field not in ('number','playlist_index') or not re.fullmatch(r'0?[1-6]d',spec))):raise ValueError('Use supported filename fields and numeric padding only')
    if template.startswith(('/','\\')) or '\\' in template or any(p in ('..','.','') for p in template.split('/')):raise ValueError('Filename templates must use relative folders without dot segments')
    parts=[safe(part.format_map(values)) for part in template.split('/')]
    if playlist and options['playlistFolders']:parts.insert(0,safe(info.get('playlist')))
    result=PurePosixPath(*parts)
    if len(str(result))>700:raise ValueError('Filename is too long')
    return str(result)


def codec(value):
    value=(value or 'none').lower()
    for name,prefix in [('h264','avc'),('hevc','hev'),('hevc','hvc'),('av1','av01'),('aac','mp4a'),('opus','opus'),('vorbis','vorbis'),('pcm','pcm')]:
        if value.startswith(prefix):return name
    return value.split('.')[0]


def select(info,o):
    formats=[f for f in info.get('formats',[]) if not f.get('has_drm') and f.get('format_id')]
    def video(f):return f.get('vcodec') not in (None,'none') or bool(f.get('height')) or (f.get('vcodec') is None and f.get('acodec') is None and f.get('ext') not in ('mp3','m4a','aac','flac','wav','opus'))
    def audio(f):return (video(f) and f.get('acodec') is None) or f.get('acodec') not in (None,'none') or (not video(f) and f.get('ext') in ('mp3','m4a','aac','flac','wav','opus','ogg'))
    def score(f):return (f.get('height') or 0,f.get('fps') or 0,f.get('tbr') or f.get('abr') or 0,f.get('filesize') or 0)
    def prefer(items,key,desired):
        if desired=='any':return items
        matching=[f for f in items if codec(f.get(key))==desired]
        if not matching and o['strictCodec']:raise ValueError('No format matches the requested '+key)
        return matching or items
    if o['exactFormats']:
        mapping={str(f['format_id']):f for f in formats}
        if set(o['exactFormats'])-mapping.keys():raise ValueError('A selected format is no longer available; analyse this entry again')
        chosen=[mapping[k] for k in o['exactFormats']]
    else:
        videos=[f for f in formats if video(f) and (not o['height'] or (f.get('height') or 0)<=o['height']) and (not o['fps'] or (f.get('fps') or 0)<=o['fps'])]
        videos=prefer(videos,'vcodec',o['videoCodec']) if o['mode']!='audio' else []
        audios=prefer([f for f in formats if audio(f)],'acodec',o['audioCodec'])
        if o['mode']=='audio':
            if not audios:raise ValueError('No audio format is available')
            chosen=[max(audios,key=lambda f:(not video(f),f.get('abr') or f.get('tbr') or 0))]
        else:
            if not videos:raise ValueError('No video format meets the resolution/frame-rate limits')
            best=max(videos,key=score);chosen=[best]
            if o['mode']=='video':
                if o['audioLanguages']:
                    for language in o['audioLanguages']:
                        group=[f for f in audios if f.get('language')==language and not video(f)]
                        if not group:raise ValueError('Separate audio is unavailable for '+language)
                        chosen.append(max(group,key=score))
                elif not audio(best):
                    separate=[f for f in audios if not video(f)]
                    if not separate:raise ValueError('Video has no compatible audio stream; choose another format or Video only')
                    chosen.append(max(separate,key=score))
    if o['mode']!='audio' and not any(video(f) for f in chosen):raise ValueError('Selected formats contain no video')
    if o['mode'] in ('video','audio') and not any(audio(f) for f in chosen):raise ValueError('Selected formats contain no audio')
    if o['mode']=='audio' and len(chosen)>1:raise ValueError('Audio extraction requires one selected format')
    if sum(video(f) for f in chosen)>1:raise ValueError('Choose one video stream')
    return chosen


def preview(info,o):
    chosen=select(info,o);warnings=[]
    encode=bool((o['sponsorCategories'] and o['sponsorAction']=='remove') or o['convert'] or o['start'] or o['end'] or o['splitChapters'] or o['chapters'] or o['audioBitrate'] or o['sampleRate'] or o['channels'])
    if o['mode']=='audio' and o['audioFormat']!='original':
        target=o['audioFormat'];current=codec(chosen[0].get('acodec'))
        encode|=not (target==current or (target=='m4a' and current=='aac') or (target=='wav' and current=='pcm'))
    if encode:warnings.append('Re-encoding is required for the requested conversion, audio settings or frame-accurate time range.')
    else:warnings.append('Original streams will be copied or remuxed; no quality conversion requested.')
    if o['preserveHDR'] and encode and any(f.get('dynamic_range') not in (None,'SDR') for f in chosen):raise ValueError('HDR preservation cannot be guaranteed during conversion; download original streams or explicitly disable Preserve HDR')
    if o['mode']=='audio' and o['audioFormat'] in ('wav','aac'):
        if o['embedThumbnail']:raise ValueError('Embedded artwork is not supported in WAV/raw AAC by this pipeline; save the thumbnail sidecar instead')
        if o['metadata'] or o['embedChapters']:warnings.append('WAV/raw AAC support limited metadata and chapters; use FLAC, MP3 or M4A for richer tags.')
    if o['mode']!='audio' and o['container']=='webm' and any(codec(f.get('vcodec')) not in ('none','vp8','vp9','av1') or codec(f.get('acodec')) not in ('none','opus','vorbis') for f in chosen):
        if not o['convert']:raise ValueError('WebM requires VP8/VP9/AV1 and Opus/Vorbis; select compatible formats or enable conversion')
    sizes=[f.get('filesize') or f.get('filesize_approx') or 0 for f in chosen]
    if o['splitChapters'] or o['chapters']:warnings.append('Chapter selection/splitting is applied after the full media download.')
    stem=filename(info,o,bool(info.get('playlist')))
    extension=o['audioFormat'] if o['mode']=='audio' and o['audioFormat']!='original' else (('mkv' if len(chosen)>1 else chosen[0].get('ext','media')) if o['container']=='original' or o['mode']=='audio' else o['container'])
    return dict(filename=stem,filePreview=stem+'/'+stem.rsplit('/',1)[-1]+'.'+extension,format='+'.join(str(f['format_id']) for f in chosen),formats=chosen,estimatedBytes=sum(sizes) if all(sizes) else None,reencode=encode,explanation=warnings)
