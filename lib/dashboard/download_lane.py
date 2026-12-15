"""Concurrent Downloader lane using the shared job store and worker protocol."""
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess as sp
import threading
import time

import downloader


class Lane:
    def __init__(self,parent):
        self.parent=parent;self.processes={};self.threads={};self.stopping=False;self.wake=threading.Event()
        self.scheduler=threading.Thread(target=self.run,daemon=True);self.scheduler.start()

    def submit(self,data,folder):
        import uuid
        key=uuid.uuid4().hex
        with self.parent.lock:
            self.parent.save(dict(id=key,tool='downloader',data=data,folder=str(folder),status='queued',elapsed=0,created=time.time(),position=time.time_ns()))
        self.wake.set();return dict(job=key)

    def action(self,request):
        p=self.parent;action=request['action'];job=p.get(request['id']);key=job['id'];status=job['status']
        if action in ('pause','resume'):
            if status!=('running' if action=='pause' else 'paused') or key not in self.processes:raise ValueError('Only an active download can be paused/resumed')
            if job.get('stage') not in ('downloading',None,'analysing'):raise ValueError('Pause is available during network transfer/analysis; post-processing must finish or be cancelled')
            os.killpg(self.processes[key].pid,signal.SIGSTOP if action=='pause' else signal.SIGCONT)
            p.save(job,status='paused' if action=='pause' else 'running');return {}
        if action=='cancel' and status in ('queued','running','paused'):
            if key in self.processes:
                try:os.killpg(self.processes[key].pid,signal.SIGKILL)
                except ProcessLookupError:pass
            p.save(job,status='cancelled',error='Cancelled; resumable checkpoints retained.');self.wake.set();return {}
        if action in ('retry','restart') and status in ('failed','cancelled','interrupted','completed'):
            if key in self.threads:raise ValueError('Previous worker is still stopping; retry shortly')
            if action=='restart':
                work=Path(job['folder'])/('.media-tools-'+key)
                shutil.rmtree(work,ignore_errors=True)
                if job['data']['action']=='download':
                    task=downloader.get('tasks',job['data']['id']);task['options']['ignoreArchive']=True;downloader.put('tasks',task['id'],task)
            p.save(job,status='queued',percent=0,error='',stage='waiting',position=time.time_ns());self.wake.set();return dict(job=key)
        if action in ('up','down') and status=='queued':
            queued=sorted((j for j in p.all() if j['tool']=='downloader' and j['status']=='queued'),key=lambda j:j.get('position',0))
            index=next(i for i,j in enumerate(queued) if j['id']==key);other=index+(-1 if action=='up' else 1)
            if 0<=other<len(queued):
                a,b=queued[index],queued[other];ap,bp=a['position'],b['position'];p.save(a,position=bp);p.save(b,position=ap)
            self.wake.set();return {}
        raise ValueError('Download state changed; refresh the queue')

    def run(self):
        while not self.stopping:
            try:maximum=downloader.settings()['maxConcurrent']
            except Exception:maximum=2
            with self.parent.lock:
                queued=sorted((j for j in self.parent.all() if j['tool']=='downloader' and j['status']=='queued'),key=lambda j:j.get('position',0))
                for job in queued[:max(0,maximum-len(self.threads))]:
                    if self.stopping:break
                    self.parent.save(job,status='running',started=time.time(),stage='analysing' if job['data']['action']=='analyse' else 'starting')
                    t=threading.Thread(target=self.execute,args=(job,),daemon=True);self.threads[job['id']]=t;t.start()
            self.wake.wait(.5);self.wake.clear()

    def execute(self,job):
        p=self.parent;key=job['id'];work=Path(job['folder'])/('.media-tools-'+key);proc=None
        try:
            work.mkdir(mode=0o700,exist_ok=True)
            if work.is_symlink():raise ValueError('Unsafe checkpoint directory')
            with p.lock:
                if self.stopping or p.get(key)['status']!='running':return
                if job['data']['action']=='download':
                    recovered=recover_publication(job['data']['id'])
                    if recovered:
                        p.save(job,status='completed',result=recovered,completed=time.time(),percent=100,stage='completed',elapsed=0)
                        shutil.rmtree(work,ignore_errors=True);return
                from download_runtime import python
                command=[python(),str(Path(__file__).with_name('download_runtime.py')),str(work)]
                if job['data']['action']=='download' and downloader.get('tasks',job['data']['id'])['options']['preventSuspend'] and shutil.which('systemd-inhibit'):
                    command=['systemd-inhibit','--what=sleep','--mode=block','--who=MediaScripts','--why=Active media download',*command]
                proc=sp.Popen(command,stdin=sp.PIPE,stdout=sp.PIPE,stderr=sp.DEVNULL,text=True,start_new_session=True)
                self.processes[key]=proc
            result={}
            with proc:
                proc.stdin.write(json.dumps(job)+'\n');proc.stdin.close()
                for line in proc.stdout:
                    result=json.loads(line)
                    if 'output' in result or 'error' in result:continue
                    with p.lock:
                        current=p.get(key)
                        if current['status'] in ('running','paused'):
                            p.save(current,**{k:v for k,v in result.items() if k in ('percent','stage','speed','eta','downloaded','total','entries')})
            with p.lock:
                job=p.get(key)
                if job['status'] not in ('running','paused'):return
                if proc.returncode or 'error' in result or 'output' not in result:raise ValueError(result.get('error') or 'Download worker stopped unexpectedly; retry to resume checkpoints')
                if result['output']:
                    source=Path(result['output'])
                    if not source.is_relative_to(work) or not source.is_dir() or source.is_symlink():raise ValueError('Unexpected output location')
                    relative=Path(result.get('relativeParent','.'))
                    if relative.is_absolute() or '..' in relative.parts:raise ValueError('Unsafe output folder')
                    folder=Path(job['folder'])
                    for part in relative.parts:
                        folder=folder/part
                        if folder.is_symlink():raise ValueError('Output folders must not be symlinks')
                        folder.mkdir(exist_ok=True)
                    # Persist the intended publication before rename for crash recovery.
                    from download_transfer import published
                    result['output']=publish_download(source,folder,job['data']['id'])
                    published(job['data']['id'],result['output'],result.get('files',[]))
                p.save(job,status='completed',result=result,completed=time.time(),percent=100,stage='completed',elapsed=time.time()-job['started'])
            shutil.rmtree(work,ignore_errors=True)
        except Exception as exc:
            with p.lock:
                job=p.get(key)
                if job['status'] in ('running','paused'):p.save(job,status='failed',error=str(exc),elapsed=time.time()-job['started'])
        finally:
            with p.lock:self.processes.pop(key,None);self.threads.pop(key,None)
            self.wake.set()

    def stop(self):
        self.stopping=True;self.wake.set()
        with self.parent.lock:
            for proc in list(self.processes.values()):
                try:os.killpg(proc.pid,signal.SIGKILL)
                except ProcessLookupError:pass
        self.scheduler.join()
        for thread in list(self.threads.values()):thread.join()


def recover_publication(task_id):
    task=downloader.get('tasks',task_id)
    target=task.get('pendingTarget')
    if not target:return None
    path=Path(target);marker=path/'.mediascripts-download.json'
    if not marker.is_file() or marker.is_symlink():return None
    data=json.loads(marker.read_text())
    if data!=task.get('publicationManifest') or data.get('task')!=task_id:raise ValueError('Publication identity changed; inspect the destination before retrying')
    import video_common
    if any(not (path/name).is_file() or video_common.digest(path/name)!=digest for name,digest in data['hashes'].items()):raise ValueError('Published files were externally modified; recovery will not overwrite them')
    from download_transfer import published
    published(task_id,str(path),list(data['hashes']))
    return dict(output=str(path),files=list(data['hashes']),message='Recovered verified publication without downloading again.',downloadTask=task_id)


def publish_download(source,folder,task_id):
    import ctypes
    import errno
    import video_common
    data=dict(task=task_id,hashes={p.name:video_common.digest(p) for p in source.iterdir() if p.is_file() and p.name!='.mediascripts-download.json'})
    marker=source/'.mediascripts-download.json';marker.write_text(json.dumps(data))
    with marker.open('rb') as f:os.fsync(f.fileno())
    libc=ctypes.CDLL(None,use_errno=True)
    if not hasattr(libc,'renameat2'):raise ValueError('Atomic no-overwrite directory publication requires renameat2')
    task=downloader.get('tasks',task_id)
    for i in range(10000):
        target=folder/(source.name+(f' ({i})' if i else ''))
        if target.exists():continue
        task['publicationManifest']=data;task['pendingTarget']=str(target);downloader.put('tasks',task_id,task)
        if libc.renameat2(-100,os.fsencode(source),-100,os.fsencode(target),1)==0:
            fd=os.open(folder,os.O_DIRECTORY);os.fsync(fd);os.close(fd);return str(target)
        error=ctypes.get_errno()
        if error==errno.EEXIST:continue
        raise OSError(error,os.strerror(error))
    raise ValueError('No free output folder name')
