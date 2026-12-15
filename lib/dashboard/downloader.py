"""Persistent Downloader metadata/tasks/settings; raw credentials never enter browser/history."""

import copy
import importlib.util
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess as sp
import sys
import time
import uuid
from urllib.parse import parse_qsl,urlsplit

import download_security as security

DEFAULTS=dict(mode='video',container='mkv',height=0,fps=0,videoCodec='any',audioCodec='any',audioFormat='original',audioBitrate=0,sampleRate=0,channels=0,audioLanguages=[],exactFormats=[],strictCodec=False,preserveHDR=True,convert=False,start=0,end=0,chapters=[],splitChapters=False,saveThumbnail=False,embedThumbnail=False,subtitles=[],autoSubtitles=False,embedSubtitles=False,metadata=True,embedChapters=True,description=False,infoJSON=False,uploadTime=True,sponsorCategories=[],sponsorAction='mark',aria2=False,rateLimit=0,connections=4,archive=True,ignoreArchive=False,template='{title} [{id}]',playlistTemplate='{playlist_index:04d} - {title} [{id}]',playlistFolders=True,maxConcurrent=2,historyDays=90,removeCompletedHours=0,notify=False,preventSuspend=False,credential=None,workflow=[],postMusic=False)
SETTING_KEYS=set(DEFAULTS)


def home():
    root=Path(os.getenv('XDG_STATE_HOME') or Path.home()/'.local/state')/'media-tools/downloader'
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    return root


class Connection(sqlite3.Connection):
    def __exit__(self,*args):
        try:return super().__exit__(*args)
        finally:self.close()


def db():
    c=sqlite3.connect(home()/'downloads.sqlite',timeout=30,factory=Connection);c.row_factory=sqlite3.Row
    c.executescript('''CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT);
    CREATE TABLE IF NOT EXISTS sources(id TEXT PRIMARY KEY,record TEXT);
    CREATE TABLE IF NOT EXISTS analyses(id TEXT PRIMARY KEY,record TEXT,created REAL);
    CREATE TABLE IF NOT EXISTS entries(id TEXT PRIMARY KEY,analysis TEXT,position INTEGER,record TEXT);
    CREATE INDEX IF NOT EXISTS playlist_order ON entries(analysis,position);
    CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY,record TEXT,updated REAL);
    CREATE TABLE IF NOT EXISTS credentials(id TEXT PRIMARY KEY,label TEXT,hosts TEXT);
    CREATE TABLE IF NOT EXISTS archive(key TEXT PRIMARY KEY,record TEXT);
    CREATE TABLE IF NOT EXISTS presets(name TEXT PRIMARY KEY,record TEXT);''')
    os.chmod(home()/'downloads.sqlite',0o600)
    return c


def clean_options(value,base=None):
    if not isinstance(value,dict) or set(value)-SETTING_KEYS:raise ValueError('Unknown downloader preference')
    options={**copy.deepcopy(base or DEFAULTS),**copy.deepcopy(value)}
    for key,default in DEFAULTS.items():
        if isinstance(default,bool) and not isinstance(options[key],bool):raise ValueError(key+' must be a boolean')
    if options['mode'] not in ('video','videoOnly','audio'):raise ValueError('Choose video/audio mode')
    if options['container'] not in ('original','mkv','mp4','webm','mov'):raise ValueError('Unsupported container')
    if options['audioFormat'] not in ('original','mp3','flac','wav','aac','m4a','opus'):raise ValueError('Unsupported audio format')
    if options['videoCodec'] not in ('any','h264','hevc','av1','vp9','vp8'):raise ValueError('Unsupported video codec preference')
    if options['audioCodec'] not in ('any','aac','opus','mp3','vorbis','flac','alac','pcm'):raise ValueError('Unsupported audio codec preference')
    for key,low,high in [('height',0,4320),('fps',0,240),('audioBitrate',0,512),('sampleRate',0,192000),('channels',0,8),('rateLimit',0,2**40),('connections',1,16),('maxConcurrent',1,8),('historyDays',0,3650),('removeCompletedHours',0,87600),('start',0,1e8),('end',0,1e8)]:
        number=float(options[key])
        if not low<=number<=high:raise ValueError('Invalid '+key)
        options[key]=int(number) if key not in ('start','end') else number
    if options['end'] and options['end']<=options['start']:raise ValueError('End must follow start')
    for key in ('audioLanguages','subtitles','exactFormats','sponsorCategories','chapters','workflow'):
        if not isinstance(options[key],list):raise ValueError(key+' must be a list')
    for language in options['audioLanguages']+options['subtitles']:
        if not re.fullmatch(r'[A-Za-z0-9_.-]{1,30}',str(language)):raise ValueError('Invalid language')
    if options['sponsorAction'] not in ('mark','remove'):raise ValueError('Invalid SponsorBlock action')
    if set(options['sponsorCategories'])-{'sponsor','intro','outro','selfpromo','preview','filler','interaction','music_offtopic','poi_highlight','chapter'}:raise ValueError('Unknown SponsorBlock category')
    if any(not isinstance(n,int) or n<0 for n in options['chapters']):raise ValueError('Invalid chapter selection')
    if len(options['exactFormats'])>16 or any(not re.fullmatch(r'[A-Za-z0-9_.:-]{1,100}',str(v)) for v in options['exactFormats']):raise ValueError('Invalid format id')
    if options['credential'] and not re.fullmatch(r'[a-f0-9]{32}',str(options['credential'])):raise ValueError('Invalid credential profile')
    import download_formats
    download_formats.filename(dict(title='Preview title',id='example',playlist_index=1,playlist='Playlist',uploader='Uploader',upload_date='20260101'),options,playlist=False)
    download_formats.filename(dict(title='Preview title',id='example',playlist_index=1,playlist='Playlist',uploader='Uploader',upload_date='20260101'),options,playlist=True)
    if (options['postMusic'] or any(s.get('tool')=='music' for s in options['workflow'] if isinstance(s,dict))) and options['mode']!='audio':raise ValueError('Automatic Music Manager transfer requires Audio only mode')
    if any(s.get('tool')=='music' for s in options['workflow'] if isinstance(s,dict)):options['postMusic']=True
    if len(options['workflow'])>8:raise ValueError('A workflow can contain at most eight steps')
    for step in options['workflow']:
        if not isinstance(step,dict) or step.get('tool') not in ('crop','resolve','video','music','ai'):raise ValueError('Unsupported automatic workflow step')
        if set(step)-{'tool','options'} or not isinstance(step.get('options',{}),dict):raise ValueError('Invalid workflow options')
        if step['tool']=='ai' and set(step.get('options',{})) & {'path','paths','task','id','folder','confirm'}:raise ValueError('AI workflow cannot read additional external inputs')
        if step['tool']=='ai' and step.get('options',{}).get('action') not in ('upscale_video','interpolate','enhance','workflow'):raise ValueError('Choose an AI media workflow; model/runtime downloads are separate explicit actions')
        if step['tool']=='crop' and set(step.get('options',{}))-{'encoder','container','quality'}:raise ValueError('Unsupported Framecut workflow option')
        if step['tool']=='resolve' and set(step.get('options',{}))-{'container','video','audio','track','sample','stereo','subs','fps'}:raise ValueError('Unsupported Resolve workflow option')
        if step['tool']=='video' and set(step.get('options',{}))-{'operation','options'}:raise ValueError('Unsupported Video Workbench workflow option')
        if step['tool']=='video' and set(step.get('options',{}).get('options',{})) & {'extra','paths','path'}:raise ValueError('Workflows cannot read additional local inputs')
        if any(security.SENSITIVE.search(str(k)) for k in step.get('options',{})):raise ValueError('Credentials do not belong in workflows')
    return options


def settings(values=None):
    with db() as c:
        stored={r['key']:json.loads(r['value']) for r in c.execute('SELECT * FROM settings')}
        options=clean_options(stored)
        if values is not None:
            options=clean_options(values,options)
            for key,value in options.items():c.execute('INSERT OR REPLACE INTO settings VALUES (?,?)',(key,json.dumps(value)))
    return options


def source(value,credential=None,resolve=True,connection=None):
    url=security.check_url(value,resolve=resolve);key=uuid.uuid4().hex
    secret=any(security.SENSITIVE.search(name) or name.lower() in ('sig','lsig','hmac','key') for name,_ in parse_qsl(urlsplit(url).query))
    if secret:security.put_secret('url:'+key,dict(url=url))
    record=dict(id=key,display=security.display_url(url),url=None if secret else url,secret=secret,credential=credential)
    if connection is None:
        with db() as c:c.execute('INSERT INTO sources VALUES (?,?)',(key,json.dumps(record)))
    else:connection.execute('INSERT INTO sources VALUES (?,?)',(key,json.dumps(record)))
    return key


def get_source(key):
    with db() as c:row=c.execute('SELECT record FROM sources WHERE id=?',(key,)).fetchone()
    if not row:raise ValueError('Download source is unavailable')
    record=json.loads(row[0]);record['url']=security.get_secret('url:'+key)['url'] if record['secret'] else record['url']
    return record


def put(table,key,value):
    with db() as c:
        if table=='analyses':c.execute('INSERT OR REPLACE INTO analyses VALUES (?,?,?)',(key,json.dumps(value),time.time()))
        elif table=='tasks':c.execute('INSERT OR REPLACE INTO tasks VALUES (?,?,?)',(key,json.dumps(value),time.time()))
        else:raise ValueError('Invalid downloader record')


def get(table,key):
    if table not in ('analyses','tasks'):raise ValueError('Invalid downloader record')
    with db() as c:row=c.execute('SELECT record FROM '+table+' WHERE id=?',(key,)).fetchone()
    if not row:raise ValueError('Downloader record unavailable')
    return json.loads(row[0])


def entry(key):
    with db() as c:row=c.execute('SELECT record FROM entries WHERE id=?',(key,)).fetchone()
    if not row:raise ValueError('Playlist entry unavailable')
    return json.loads(row[0])


def public_entry(record):
    return {k:v for k,v in record.items() if k not in ('source','ieKey')}


def public_info(info):
    fields='id title uploader channel duration upload_date timestamp description webpage_url extractor_key availability live_status'.split()
    out={key:info.get(key) for key in fields}
    out['description']=str(out.get('description') or '')[:16000]
    out['webpage_url']=security.display_url(str(out.get('webpage_url') or ''))
    out['chapters']=[dict(title=str(c.get('title') or ''),start_time=c.get('start_time'),end_time=c.get('end_time')) for c in info.get('chapters') or []]
    out['subtitles']=sorted((info.get('subtitles') or {}).keys());out['automatic_captions']=sorted((info.get('automatic_captions') or {}).keys())
    names='format_id ext vcodec acodec width height fps tbr abr asr audio_channels language filesize filesize_approx dynamic_range format_note'.split()
    out['formats']=[{key:f.get(key) for key in names} for f in info.get('formats') or [] if f.get('has_drm') is not True]
    if not out['formats'] and info.get('url') and info.get('ext'):
        out['formats']=[{key:info.get(key) for key in names}|dict(format_id=info.get('format_id') or info['ext'])]
    return out


class Logger:
    def __init__(self,task=None,secrets=()):self.task=task;self.secrets=secrets;self.messages=[]
    def write(self,message):
        message=security.redact(message,self.secrets)
        self.messages.append(message);self.messages=self.messages[-200:]
        if self.task:
            path=home()/'tasks'/self.task/'diagnostic.log';path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
            if path.exists() and path.stat().st_size>2*1024*1024:path.write_text('[Earlier diagnostics expired]\n')
            with path.open('a') as f:f.write(message+'\n')
            os.chmod(path,0o600)
    def debug(self,message):
        if not message.startswith('[debug]'):self.write(message)
    def warning(self,message):self.write(message)
    def error(self,message):self.write(message)


def auth_options(record):
    url=record['url'];profile=record.get('credential');options={};fds=[];secrets=[url]
    if profile:
        with db() as c:row=c.execute('SELECT hosts FROM credentials WHERE id=?',(profile,)).fetchone()
        if not row:raise ValueError('Credential profile no longer exists')
        host=urlsplit(url).hostname
        allowed=json.loads(row['hosts'])
        if not any(host==h or host.endswith('.'+h) for h in allowed):raise ValueError('Credential profile is not authorised for this host')
        data=security.get_secret('profile:'+profile)
        if data.get('username'):options['username']=data['username']
        if data.get('password'):options['password']=data['password']
        if data.get('cookies'):
            fd,path=security.cookie_fd(data['cookies']);fds.append(fd);options['cookiefile']=path
        secrets.extend(data.values())
    return options,fds,secrets


def base_options(logger):
    runtimes={}
    import shutil
    for name in ('deno','node'):
        if shutil.which(name):runtimes[name]={'path':shutil.which(name)}
    return dict(quiet=True,noprogress=True,no_warnings=False,logger=logger,ignoreerrors=False,skip_download=True,socket_timeout=20,retries=3,fragment_retries=3,extractor_retries=2,js_runtimes=runtimes,remote_components=set(),cachedir=str(home()/'extractor-cache'),usenetrc=False)


def analyse(d,work,report):
    analysis=get('analyses',d['id']);record=get_source(analysis['source']);auth,fds,secrets=auth_options(record);logger=Logger(secrets=secrets)
    options={**base_options(logger),**auth,'extract_flat':'in_playlist','lazy_playlist':True,'ignoreerrors':True}
    completed=0
    with db() as c:c.execute('DELETE FROM entries WHERE analysis=?',(d['id'],))
    try:
        with security.guarded_ydl(options) as ydl:
            info=ydl.extract_info(record['url'],download=False)
            if not info:raise ValueError('No downloadable media information was returned')
            entries=info.get('entries') if info.get('_type') in ('playlist','multi_video') else [info]
            title=str(info.get('title') or 'Download')[:1000]
            for position,item in enumerate(entries,1):
                if position>100000:raise ValueError('Playlist exceeds 100000 entries; analyse a smaller channel/playlist')
                if not item:
                    key=uuid.uuid4().hex
                    unavailable=dict(id=key,title='Unavailable playlist entry',position=position,unavailable=True,playlist=title)
                    with db() as c:c.execute('INSERT INTO entries VALUES (?,?,?,?)',(key,d['id'],position,json.dumps(unavailable)))
                    completed+=1;continue
                key=uuid.uuid4().hex
                url=item.get('webpage_url') or item.get('url')
                if not url or not str(url).startswith(('http://','https://')):
                    if (item.get('ie_key') or '').lower()=='youtube' and re.fullmatch(r'[A-Za-z0-9_-]{6,30}',str(item.get('id',''))):url='https://www.youtube.com/watch?v='+item['id']
                    else:
                        key=uuid.uuid4().hex;unavailable=dict(id=key,title=str(item.get('title') or 'Unsupported playlist entry'),position=position,unavailable=True,playlist=title)
                        with db() as c:c.execute('INSERT INTO entries VALUES (?,?,?,?)',(key,d['id'],position,json.dumps(unavailable)))
                        completed+=1;continue
                source_id=analysis['source'] if info is item else source(url,record.get('credential'),resolve=False)
                normalized={**public_info(item), 'id':key,'source':source_id,'ieKey':item.get('ie_key'),'position':item.get('playlist_index') or position,'playlist':title if info is not item else '', 'ready':bool(item.get('formats'))}
                normalized['mediaId']=str(item.get('id') or key)
                normalized['id']=key
                normalized['thumbnail']=thumbnail(ydl,item) if completed<50 else None
                with db() as c:c.execute('INSERT INTO entries VALUES (?,?,?,?)',(key,d['id'],int(normalized['position']),json.dumps(normalized)))
                completed+=1
                if completed%20==0:report(dict(stage='analysing',entries=completed))
            analysis.update(status='completed',title=title,total=completed,errors=logger.messages[-10:]);put('analyses',d['id'],analysis)
    except Exception as exc:
        analysis.update(status='failed',error=security.redact(exc,secrets));put('analyses',d['id'],analysis);raise ValueError(analysis['error']) from None
    finally:
        for fd in fds:os.close(fd)
    return dict(output='',message=f'Analysed {completed} media entries. No downloads started.',analysis=d['id'])


def hydrate(key):
    item=entry(key);record=get_source(item['source']);auth,fds,secrets=auth_options(record);logger=Logger(secrets=secrets)
    try:
        with security.guarded_ydl({**base_options(logger),**auth,'noplaylist':True}) as ydl:
            raw=ydl.extract_info(record['url'],download=False)
            thumb=thumbnail(ydl,raw or {})
        if not raw or raw.get('_type')=='playlist':raise ValueError('Select an individual playlist entry')
        item.update(public_info(raw),ready=True,thumbnail=thumb);item['id']=key;item['mediaId']=str(raw.get('id') or key)
        with db() as c:c.execute('UPDATE entries SET record=? WHERE id=?',(json.dumps(item),key))
        return public_entry(item)
    except Exception as exc:raise ValueError(security.redact(exc,secrets)) from None
    finally:
        for fd in fds:os.close(fd)


def start_analysis(url,credential=None):
    key=uuid.uuid4().hex
    put('analyses',key,dict(id=key,source=source(url,credential),status='queued',title='',total=0))
    return key


def api(d):
    action=d['action']
    if action=='settings':return settings(d.get('values'))
    if action=='analyses':
        with db() as c:rows=c.execute('SELECT record FROM analyses ORDER BY created DESC LIMIT 100').fetchall()
        return dict(analyses=[{k:v for k,v in json.loads(r[0]).items() if k!='source'} for r in rows])
    if action=='entries':
        limit=max(1,min(100,int(d.get('limit',50))));offset=max(0,int(d.get('offset',0)));where='analysis=?';args=[d['id']]
        if d.get('search'):where+=' AND json_extract(record,\'$.title\') LIKE ?';args.append('%'+d['search']+'%')
        with db() as c:
            total=c.execute('SELECT count(*) FROM entries WHERE '+where,args).fetchone()[0]
            rows=c.execute('SELECT record FROM entries WHERE '+where+' ORDER BY position LIMIT ? OFFSET ?',(*args,limit,offset)).fetchall()
        return dict(total=total,entries=[public_entry(json.loads(r[0])) for r in rows])
    if action=='entry':return hydrate(d['id'])
    if action=='preview':
        import download_formats
        item=entry(d['id']);options=clean_options(d.get('options',{}),settings())
        return download_formats.preview(item,options)
    if action=='credentials':
        operation=d.get('operation','list')
        if operation=='save':
            hosts=d.get('hosts',[])
            if not hosts or any(not re.fullmatch(r'[a-zA-Z0-9.-]+',h) for h in hosts):raise ValueError('Specify the authorised website hosts')
            key=uuid.uuid4().hex
            value={k:str(d.get(k) or '') for k in ('username','password','cookies')}
            security.put_secret('profile:'+key,value)
            with db() as c:c.execute('INSERT INTO credentials VALUES (?,?,?)',(key,str(d['label'])[:100],json.dumps(hosts)))
        elif operation=='delete':
            security.delete_secret('profile:'+d['id'])
            with db() as c:c.execute('DELETE FROM credentials WHERE id=?',(d['id'],))
        with db() as c:return dict(credentials=[dict(r,hosts=json.loads(r['hosts'])) for r in c.execute('SELECT * FROM credentials')])
    if action=='presets':
        operation=d.get('operation','list')
        with db() as c:
            if operation=='save':
                values=clean_options(d['options'],settings());values['credential']=None
                c.execute('INSERT OR REPLACE INTO presets VALUES (?,?)',(str(d['name'])[:100],json.dumps(values)))
            elif operation=='delete':c.execute('DELETE FROM presets WHERE name=?',(d['name'],))
            return dict(presets={r['name']:json.loads(r['record']) for r in c.execute('SELECT * FROM presets')})
    raise ValueError('Unknown downloader action')


def thumbnail(ydl,info):
    """Fetch/cache bounded thumbnails through the same network guard, not browsers."""
    url=info.get('thumbnail')
    if not url:return None
    try:
        import io
        from PIL import Image
        with ydl.urlopen(url) as response:data=response.read(8*1024*1024+1)
        if len(data)>8*1024*1024:return None
        with Image.open(io.BytesIO(data)) as image:
            if image.width*image.height>40000000:return None
            image.thumbnail((640,640));image=image.convert('RGB')
            key=uuid.uuid4().hex;folder=home()/'thumbnails';folder.mkdir(mode=0o700,exist_ok=True)
            image.save(folder/(key+'.jpg'),quality=82)
        return '/downloader/asset/'+key+'.jpg'
    except Exception:return None


def dependencies():
    import shutil
    from download_runtime import python
    versions={}
    for name in ('ffmpeg','ffprobe','aria2c'):
        path=shutil.which(name)
        if not path:versions[name]=dict(available=False,version='Not installed');continue
        try:
            result=sp.run([path,'--version' if name=='aria2c' else '-version'],capture_output=True,text=True,timeout=10)
            versions[name]=dict(available=result.returncode==0,version=result.stdout.splitlines()[0][:200])
        except (OSError,sp.TimeoutExpired):versions[name]=dict(available=False,version='Could not query')
    try:
        version=sp.check_output([python(),'-c','import yt_dlp.version;print(yt_dlp.version.__version__)'],stderr=sp.DEVNULL,text=True,timeout=10).strip()
        versions['yt-dlp']=dict(available=True,version=version,isolated=Path(python()).absolute()!=Path(sys.executable).absolute())
    except (OSError,sp.SubprocessError):versions['yt-dlp']=dict(available=False,version='Not installed')
    return dict(dependencies=versions,keyring=importlib.util.find_spec('keyring') is not None)


def dispatch(data,manager,pick):
    """Server adapter: only opaque IDs/options go into shared queue history."""
    action=data['action']
    if action=='analyse':
        urls=data.get('urls')
        if not isinstance(urls,list) or not 1<=len(urls)<=100:raise ValueError('Enter 1–100 URLs per analysis request')
        result=[]
        for url in urls:
            key=start_analysis(url,data.get('credential'));job=manager.submit('downloader',dict(action='analyse',id=key),home());result.append(dict(analysis=key,**job))
        return dict(analyses=result)
    if action=='download':
        from media_settings import load_folders,check_folder
        import download_transfer
        options=clean_options(data.get('options',{}),settings())
        folder=data.get('folder') or load_folders()['download_audio' if options['mode']=='audio' else 'downloader'] or load_folders()['default']
        if not folder:raise ValueError('Choose a download folder or set a default in Settings')
        folder=str(Path(check_folder(folder)).resolve())
        # Entire matching playlist selections are resolved server-side, beyond displayed pages.
        ids=data.get('ids',[])
        if data.get('analysis') and data.get('all'):
            with db() as c:rows=c.execute('SELECT record FROM entries WHERE analysis=? ORDER BY position',(data['analysis'],)).fetchall()
            records=[json.loads(row[0]) for row in rows]
            if data.get('search'):records=[r for r in records if data['search'].casefold() in str(r.get('title') or '').casefold()]
            ids=[r['id'] for r in records if not r.get('unavailable')]
        if data.get('analysis') and data.get('ranges'):
            positions=set()
            for part in str(data['ranges']).split(','):
                if not re.fullmatch(r'\s*\d+(?:\s*-\s*\d+)?\s*',part):raise ValueError('Use playlist ranges such as 1-5,8,12-15')
                pair=list(map(int,part.split('-')));a=pair[0];b=pair[-1]
                if a<1 or b<a or b-a>100000:raise ValueError('Invalid playlist range')
                positions.update(range(a,b+1))
            with db() as c:rows=c.execute('SELECT id,position,record FROM entries WHERE analysis=? ORDER BY position',(data['analysis'],)).fetchall()
            ids=[r['id'] for r in rows if r['position'] in positions and not json.loads(r['record']).get('unavailable')]
        if not isinstance(ids,list) or not 1<=len(ids)<=100000:raise ValueError('Select at least one available entry')
        tasks=[download_transfer.create(key,options,folder) for key in dict.fromkeys(ids)]
        jobs=[manager.submit('downloader',dict(action='download',id=task),folder) for task in tasks]
        settings(options);return dict(jobs=jobs)
    if action=='jobs':
        values=[]
        for job in manager.all():
            if job['tool']!='downloader':continue
            value=dict(job)
            if job['data']['action']=='download':
                try:
                    task=get('tasks',job['data']['id']);item=entry(task['entry']);value.update(title=item.get('title'),thumbnail=item.get('thumbnail'),task=task['id'])
                except ValueError:pass
            else:value['title']='Analyse links' if job['data']['action']=='analyse' else 'Update isolated yt-dlp'
            hours=settings()['removeCompletedHours']
            if hours and job['status']=='completed' and time.time()-job.get('completed',job.get('started',job.get('created',0))+job.get('elapsed',0))>hours*3600:value['hideFromQueue']=True
            values.append(value)
        return dict(jobs=values)
    if action=='pick':return dict(path=pick('--getexistingdirectory',Path.home()))
    if action=='dependencies':return dependencies()
    if action=='update':
        if any(j['tool']=='downloader' and j['status'] in ('queued','running','paused') for j in manager.all()):raise ValueError('Finish or cancel active downloader jobs before updating')
        # Update in a separate queued worker; avoids blocking the HTTP server.
        return manager.submit('downloader',dict(action='update'),home())
    if action=='skipWorkflow':
        job=manager.get(data['id'])
        if job['tool']!='downloader' or job['data']['action']!='download' or job['status'] not in ('failed','cancelled','interrupted'):raise ValueError('Choose a stopped download')
        task=get('tasks',job['data']['id']);task['options']['workflow']=[];task['options']['postMusic']=False;put('tasks',task['id'],task)
        return manager.action(dict(action='retry',id=job['id']))
    if action in ('open','reveal','logs','discard','remove'):
        job=manager.get(data['id'])
        if job['tool']!='downloader':raise ValueError('Choose a downloader item')
        if action=='logs':
            key=job['data']['id'];path=home()/'tasks'/key/'diagnostic.log'
            return dict(log=path.read_text()[-24000:] if path.is_file() else job.get('error','No diagnostics yet'))
        if action in ('discard','remove'):
            if job['status'] in ('running','queued','paused'):raise ValueError('Cancel this item before removing its checkpoints')
            shutil=__import__('shutil');shutil.rmtree(Path(job['folder'])/('.media-tools-'+job['id']),ignore_errors=True)
            if action=='remove':
                with manager.lock,manager.db:manager.db.execute('DELETE FROM jobs WHERE id=?',(job['id'],))
            return {}
        result=job.get('result',{});output=Path(result.get('output',''))
        if job['status']!='completed' or not output.is_dir():raise ValueError('Completed output folder is unavailable')
        name=data.get('file') or next(iter(result.get('files',[])),None)
        if not name or name not in result.get('files',[]) or Path(name).name!=name:raise ValueError('Choose a registered downloaded file')
        path=output/name
        if not path.is_file() or path.is_symlink():raise ValueError('Downloaded file is unavailable')
        command=['dolphin','--select',str(path)] if action=='reveal' else ['xdg-open',str(path)]
        sp.Popen(command,stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.DEVNULL);return {}
    return api(data)


def serve(request,endpoint):
    match=re.fullmatch(r'asset/([a-f0-9]{32})\.jpg',endpoint)
    if not match:return request.send_error(404)
    path=home()/'thumbnails'/(match[1]+'.jpg')
    if not path.is_file():return request.send_error(404)
    import video_common
    return video_common.serve_file(request,path,'image/jpeg')


_last_cleanup=0

def cleanup(manager=None):
    global _last_cleanup
    now=time.time()
    if now-_last_cleanup<3600:return
    _last_cleanup=now
    for path in (home()/'thumbnails').glob('*.jpg'):
        if path.is_file() and not path.is_symlink() and now-path.stat().st_mtime>30*86400:path.unlink()
    if manager:
        days=settings()['historyDays']
        if days:
            with manager.lock,manager.db:
                for job in manager.all():
                    if job['tool']=='downloader' and job['status']=='completed' and now-job.get('created',now)>days*86400:
                        manager.db.execute('DELETE FROM jobs WHERE id=?',(job['id'],))
