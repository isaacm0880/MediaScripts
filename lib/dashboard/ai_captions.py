"""Persistent, editable local transcripts and deterministic Unicode subtitle exports."""
import copy
import json
import math
from pathlib import Path
import re
import uuid

import ai_models as models
import video_common as media


def project(key):
    if not re.fullmatch('[a-f0-9]{32}',key):raise ValueError('Invalid transcript project')
    return models.home()/'transcripts'/(key+'.json')


def load(key):return json.loads(project(key).read_text())


def create(path,words,language='unknown',offset=0):
    from video_tools import file_stamp
    key=uuid.uuid4().hex
    doc=dict(id=key,source=file_stamp(path),language=language,revision=0,words=[dict(text=str(w['text']),start=float(w['start'])+offset,end=float(w['end'])+offset) for w in words],history=[],future=[])
    validate(doc['words']);models.save(project(key),doc);return doc


def validate(words):
    if not isinstance(words,list) or len(words)>200000:raise ValueError('Transcript requires a word list (maximum 200000)')
    previous=-1
    for word in words:
        if set(word)-{'text','start','end','confidence'}:raise ValueError('Unknown word field')
        a,b=float(word['start']),float(word['end'])
        if not math.isfinite(a+b) or a<0 or b<=a or a<previous:raise ValueError('Invalid or out-of-order word timestamps')
        if not isinstance(word['text'],str) or len(word['text'])>10000:raise ValueError('Invalid transcript text')
        previous=a


def edit(d):
    doc=load(d['id'])
    if int(d['revision'])!=doc['revision']:raise ValueError('Transcript changed; reload before editing')
    action=d.get('operation','replace')
    if action in ('undo','redo'):
        source='history' if action=='undo' else 'future';target='future' if action=='undo' else 'history'
        if not doc[source]:raise ValueError('Nothing to '+action)
        doc[target].append(doc['words']);doc['words']=doc[source].pop()
    else:
        words=copy.deepcopy(d.get('words',doc['words']))
        shift=float(d.get('offset',0))
        for word in words:word['start']=float(word['start'])+shift;word['end']=float(word['end'])+shift
        validate(words);doc['history']=(doc['history']+[doc['words']])[-50:];doc['words']=words;doc['future']=[]
    doc['revision']+=1;models.save(project(doc['id']),doc);return doc


def parse(raw):
    words=[];precise=True
    for line in raw.get('transcription',[]):
        tokens=line.get('tokens') or [];good=[]
        for t in tokens:
            offsets=t.get('offsets') or {};a=offsets.get('from',-1);b=offsets.get('to',-1);text=t.get('text','')
            if t.get('id',0)>=50257 or a<0 or not text.strip():continue
            if b<=a:
                if good and re.fullmatch(r'[^\w\s]+',text):good[-1]['text']+=text
                continue
            good.append(dict(text=text,start=a/1000,end=b/1000))
        if not good:
            precise=False;offset=line.get('offsets',{});text=str(line.get('text') or '').strip()
            if text and offset.get('to',0)>offset.get('from',0):good=[dict(text=text,start=offset['from']/1000,end=offset['to']/1000)]
        for index,token in enumerate(good):
            if index and words and not token['text'].startswith((' ','\n')):
                words[-1]['text']+=token['text'];words[-1]['end']=max(words[-1]['end'],token['end'])
            else:words.append({**token,'text':token['text'].strip()})
    validate(words)
    return words,precise


def transcribe(d,work,report):
    path=Path(d['path']).expanduser().resolve(strict=True);model=models.require(d['model']);prefs=models.settings()
    if models.CATALOG[d['model']]['kind']!='captions':raise ValueError('Choose a Whisper model')
    language=d.get('language','auto')
    if not re.fullmatch('[a-z]{2,3}|auto',language):raise ValueError('Invalid language code')
    start=float(d.get('start',0));end=float(d.get('end',0))
    if start<0 or end and end<=start:raise ValueError('Invalid transcription range')
    clip=work/'speech.wav';args=['-ss',str(start),'-i',path]
    if end:args+=['-t',str(end-start)]
    media.run(media.ffmpeg([*args,'-map','0:a:0','-ac','1','-ar','16000','-c:a','pcm_s16le',clip]))
    report(5);output=work/'transcript'
    if models.CATALOG[d['model']]['runtime']=='ai-asr':
        import os
        runtime=Path(os.getenv('XDG_DATA_HOME') or Path.home()/'.local/share')/'media-tools/ai-asr/bin/python'
        if not runtime.is_file():raise ValueError('Install the optional CPU ASR runtime first')
        media.run([runtime,Path(__file__).with_name('ai_asr.py'),d['model'],model,clip,output.with_suffix('.json'),language,'1' if d.get('translate') else '0',str(prefs['threads'])])
    else:
        command=[models.executable('captions'),'-m',model/models.CATALOG[d['model']]['files'][0]['name'],'-f',clip,'-l',language,'-t',str(prefs['threads']),'-ojf','-of',output,'-sow','-ml','60']
        if prefs['backend']=='cpu':command+=['-ng']
        if d.get('translate'):command+=['-tr']
        media.run(command)
    raw=json.loads(output.with_suffix('.json').read_text());words,precise=parse(raw)
    doc=create(path,words,raw.get('result',{}).get('language',language),start);doc['wordTiming']='token estimates' if precise else 'segment only; token timing unavailable';models.save(project(doc['id']),doc)
    report(100);return dict(output='',project=doc['id'],message='Local transcript ready for review. '+doc['wordTiming'])


def captions(doc,options):
    words=copy.deepcopy(doc['words']);validate(words)
    maximum=int(options.get('maxLength',42));duration=float(options.get('maxDuration',6));minimum=float(options.get('minDuration',.4));offset=float(options.get('offset',0))
    if not 8<=maximum<=160 or not .2<=duration<=30 or not 0<=minimum<=duration:raise ValueError('Invalid caption length/duration')
    censored={w.casefold() for w in options.get('profanityWords',[]) if isinstance(w,str)} if options.get('profanity') else set()
    segments=[];group=[]
    def finish():
        if not group:return
        text=' '.join(w['text'] for w in group);lines=[];current=''
        for word in [piece for item in text.split() for piece in (item[i:i+maximum] for i in range(0,len(item),maximum))]:
            if current and len(current)+len(word)+1>maximum:lines.append(current);current=word
            else:current=(current+' '+word).strip()
        if current:lines.append(current)
        a=group[0]['start']+offset;b=min(a+duration,max(group[-1]['end']+offset,a+minimum))
        if a<0:raise ValueError('Timing offset moves a caption before zero')
        segments.append(dict(start=a,end=b,text='\n'.join(lines)));group.clear()
    for word in words:
        if re.sub(r'[^\w]','',word['text']).casefold() in censored:word['text']='*'*len(word['text'])
        if group and (word['end']-group[0]['start']>duration or len(' '.join(w['text'] for w in group))+len(word['text'])>maximum*2):finish()
        group.append(word)
        if re.search(r'[.!?。！？]$',word['text']):finish()
    finish()
    for i in range(len(segments)-1):segments[i]['end']=min(segments[i]['end'],segments[i+1]['start'])
    if any(s['end']<=s['start'] for s in segments):raise ValueError('Caption timings overlap or have zero duration; edit word timings')
    return segments


def clock(seconds,separator=',',ass=False):
    units=100 if ass else 1000;n=round(seconds*units);h,n=divmod(n,3600*units);m,n=divmod(n,60*units);s,ms=divmod(n,units)
    return f'{h}:{m:02}:{s:02}.{ms:02}' if ass else f'{h:02}:{m:02}:{s:02}{separator}{ms:03}'


def render(doc,fmt,options):
    rows=captions(doc,options)
    if fmt=='json':return json.dumps(dict(language=doc['language'],words=doc['words'],captions=rows),ensure_ascii=False,indent=2)
    if fmt=='txt':return '\n'.join(s['text'] for s in rows)+'\n'
    if fmt=='srt':return '\n'.join(f'{i+1}\n{clock(s["start"])} --> {clock(s["end"])}\n{s["text"]}\n' for i,s in enumerate(rows))
    if fmt=='vtt':return 'WEBVTT\n\n'+'\n'.join(f'{clock(s["start"],".")} --> {clock(s["end"],".")}\n{s["text"]}\n' for s in rows)
    if fmt=='lrc':
        return '\n'.join(f'[{int(s["start"]//60):02}:{s["start"]%60:05.2f}]'+s['text'].replace('\n',' ') for s in rows)+'\n'
    if fmt=='ass':
        header='[Script Info]\nScriptType: v4.00+\nPlayResX: 1920\nPlayResY: 1080\n\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\nStyle: Default,Arial,48,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,2,1,2,40,40,40,1\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n'
        for s in rows:
            text=s['text'].replace('\\','\\\\').replace('{','\\{').replace('}','\\}').replace('\n',r'\N')
            header+=f'Dialogue: 0,{clock(s["start"],ass=True)},{clock(s["end"],ass=True)},Default,,0,0,0,,{text}\n'
        return header
    raise ValueError('Choose SRT, VTT, TXT, JSON, ASS or LRC')


def export(d,work):
    doc=load(d['id']);fmt=d.get('format','srt');folder=work/'Captions';folder.mkdir();target=folder/('captions.'+fmt)
    target.write_text(render(doc,fmt,d.get('options',{})),encoding='utf8')
    if d.get('video') in ('embed','burn'):
        source=Path(doc['source']['path']);stat=source.stat()
        if doc['source']['stamp']!=[stat.st_dev,stat.st_ino,stat.st_size,stat.st_mtime_ns]:raise ValueError('Transcript source changed; inspect before exporting')
        srt=folder/'captions.srt';srt.write_text(render(doc,'srt',d.get('options',{})),encoding='utf8');output=folder/'captioned.mkv'
        if d['video']=='embed':args=['-i',source,'-i',srt,'-map','0','-map','1:s:0','-c','copy','-c:s','srt']
        else:
            # Fixed relative subtitle path avoids FFmpeg filter path injection.
            args=['-i',source,'-map','0:V:0','-map','0:a?','-vf','subtitles=captions.srt','-c:v','libx264','-crf','18','-c:a','copy']
        media.run(media.ffmpeg([*args,output]),cwd=folder);media.decode(output)
    return dict(output=str(folder),files=[p.name for p in folder.iterdir()],message='Reviewed captions exported. Burn-in re-encodes video; embedding copies source streams.')
