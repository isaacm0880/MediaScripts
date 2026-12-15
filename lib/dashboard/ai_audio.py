"""Local neural denoising and chunked, explicitly installed Demucs separation."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys

import ai_models as models
import video_common as media


def enhance(d,work,report):
    model=models.require('rnnoise-speech');source=Path(d['path']).expanduser().resolve(strict=True);strength=float(d.get('strength',.8))
    if not 0<=strength<=1:raise ValueError('Enhancement strength must be 0–1')
    folder=work/'Enhanced audio';folder.mkdir();output=folder/'enhanced.wav'
    # A fixed local copy avoids FFmpeg filter path quoting/injection.
    import shutil
    shutil.copyfile(model/'speech.rnnn',folder/'model.rnnn')
    media.run(media.ffmpeg(['-i',source,'-map','0:a:0','-af',f'aresample=48000,arnndn=m=model.rnnn:mix={strength}','-c:a','pcm_s24le',output]),cwd=folder)
    (folder/'model.rnnn').unlink();report(100)
    return dict(output=str(folder),files=[output.name],message='Local RNNoise enhancement; compare against the original before replacing dialogue.')


def python():
    path=Path(os.getenv('XDG_DATA_HOME') or Path.home()/'.local/share')/'media-tools/ai-stems/bin/python'
    if not path.is_file():raise ValueError('Install the optional isolated CPU stems runtime first')
    return str(path)


def separate(d,work,report):
    model=models.require('demucs-mdx');runtime=python();folder=work/'Separated stems';folder.mkdir()
    # Runtime verifies the pinned model again. It never calls a remote repo.
    command=[runtime,str(Path(__file__)),'--separate',str(model),str(Path(d['path']).expanduser().resolve(strict=True)),str(folder),str(models.settings()['threads'])]
    import tempfile
    with tempfile.TemporaryFile() as log,sp.Popen(command,stdin=sp.DEVNULL,stdout=sp.PIPE,stderr=log,text=True) as proc:
        for line in proc.stdout:
            if line.startswith('AI_PROGRESS '):report(float(line.split()[1]))
        if proc.wait():
            log.seek(0,2);log.seek(max(0,log.tell()-2500));raise ValueError(log.read().decode(errors='replace') or 'Stem separation failed')
    return dict(output=str(folder),files=[p.name for p in folder.glob('*.wav')],message='Local Demucs stems. Instrumental is the sum of non-vocal stems; vocals are not guaranteed isolated dialogue.')


def mix(d,work,report):
    import ai_tools
    result=ai_tools.load_result(d['id']);folder=work/'Stem mix';folder.mkdir();inputs=[];filters=[];selected=[]
    gains=d.get('gains',{});solo=set(d.get('solo',[]));mute=set(d.get('mute',[]))
    files={p.stem:p for p in Path(result['output']).glob('*.wav')}
    if set(gains)-files.keys() or solo-files.keys() or mute-files.keys():raise ValueError('Unknown stem')
    for name,path in files.items():
        if name in mute or solo and name not in solo:continue
        gain=float(gains.get(name,1))
        if not 0<=gain<=4:raise ValueError('Stem gain must be 0–4')
        index=len(selected);inputs+=['-i',path];filters.append(f'[{index}:a]volume={gain}[s{index}]');selected.append(index)
    if not selected:raise ValueError('Select at least one audible stem')
    filters.append(''.join(f'[s{i}]' for i in selected)+f'amix=inputs={len(selected)}:normalize=0,alimiter=limit=0.98:level=0[out]')
    output=folder/'mixed.wav';media.run(media.ffmpeg([*inputs,'-filter_complex',';'.join(filters),'-map','[out]','-c:a','pcm_s24le',output]));report(100)
    if d.get('video'):
        if result.get('sourceStamp'):media.unchanged(result['sourceStamp'])
        # Original source recorded with the separation result; no arbitrary extra input.
        source=result['source'];target=folder/'soundtrack.mkv'
        media.run(media.ffmpeg(['-i',source,'-i',output,'-map','0:V:0','-map','1:a:0','-map','0:s?','-c','copy','-shortest',target]));media.decode(target)
    return dict(output=str(folder),files=[p.name for p in folder.iterdir()],message='Reviewed stems mixed. Video soundtrack replacement copies video and compatible subtitle streams.')


def run_separation(model,source,folder,threads):
    import numpy as np
    import soundfile as sf
    import torch
    from demucs.pretrained import get_model
    from demucs.apply import apply_model
    torch.set_num_threads(int(threads));network=get_model('5d2d6c55',repo=Path(model));network.cpu().eval()
    rate=network.samplerate;channels=network.audio_channels
    data=json.loads(sp.check_output(['ffprobe','-v','error','-show_format','-of','json',source]));duration=float(data['format']['duration'])
    names=network.sources;outputs={name:sf.SoundFile(str(Path(folder)/(name+'.wav')),mode='w',samplerate=rate,channels=channels,subtype='PCM_24') for name in names}
    # Bounded overlap context, trim each result back to its original chunk.
    size=8;context=1
    try:
        for index,start in enumerate(np.arange(0,duration,size)):
            a=max(0,start-context);end=min(duration,start+size+context)
            clip=Path(folder)/'chunk.wav'
            media.run(media.ffmpeg(['-ss',str(a),'-i',source,'-t',str(end-a),'-ac',str(channels),'-ar',str(rate),'-c:a','pcm_f32le',clip]))
            samples,_=sf.read(clip,dtype='float32',always_2d=True);wave=torch.from_numpy(samples.T)
            ref=wave.mean(0);mean=ref.mean();std=ref.std().clamp_min(1e-6)
            with torch.inference_mode():stems=apply_model(network,((wave-mean)/std)[None],device='cpu',split=True,overlap=.25,shifts=0,progress=False)[0]
            stems=stems*std+mean
            left=round((start-a)*rate);count=round(min(size,duration-start)*rate)
            for name,stem in zip(names,stems):outputs[name].write(stem[:,left:left+count].T.numpy())
            clip.unlink();print('AI_PROGRESS '+str(min(99,100*(start+size)/duration)),flush=True)
    finally:
        for output in outputs.values():output.close()
    # Instrumental is derived after stems and is labelled as a sum.
    paths=[Path(folder)/(name+'.wav') for name in names if name!='vocals'];args=[]
    for path in paths:args+=['-i',path]
    media.run(media.ffmpeg([*args,'-filter_complex',f'amix=inputs={len(paths)}:normalize=0,alimiter=limit=0.98:level=0','-c:a','pcm_s24le',Path(folder)/'instrumental.wav']))


if __name__=='__main__':
    try:run_separation(*sys.argv[2:])
    except Exception as exc:print(str(exc),file=sys.stderr);raise SystemExit(1)
