"""Build FFmpeg options for Resolve Converter Web."""

VIDEO = {
    'copy': ['-c:v', 'copy'],
    'h264': ['-c:v','libx264','-crf','17','-pix_fmt','yuv420p'],
    'hevc': ['-c:v','libx265','-crf','18','-pix_fmt','yuv420p10le'],
    'prores': ['-c:v','prores_ks','-profile:v','2','-pix_fmt','yuv422p10le'],
    'prores_hq': ['-c:v','prores_ks','-profile:v','3','-pix_fmt','yuv422p10le'],
}
for profile in ('lb','sq','hq','hqx','444'):
    pix={'444':'yuv444p10le','hqx':'yuv422p10le'}.get(profile,'yuv422p')
    VIDEO['dnxhr_'+profile]=['-c:v','dnxhd','-profile:v','dnxhr_'+profile,'-pix_fmt',pix]

def build(path, meta, d):
    ext, video, audio = d['container'], d['video'], d['audio']
    if ext not in ('mov','mkv','mp4') or video not in VIDEO:
        raise ValueError('Choose a supported format and video codec.')
    if audio not in ('copy','none','pcm_s16le','pcm_s24le','pcm_s32le','aac','flac'):
        raise ValueError('Unknown audio codec.')
    if ext=='mp4' and (video not in ('copy','h264','hevc') or audio.startswith('pcm')):
        raise ValueError('Choose MOV or MKV for PCM, DNxHR or ProRes.')
    if audio=='flac' and ext!='mkv':
        raise ValueError('Select MKV for FLAC.')
    args=['-i',str(path),'-map','0:V:0',*VIDEO[video]]
    if video!='copy':
        rate=d.get('fps','source')
        if rate=='source':
            args+=['-fps_mode:v:0','passthrough']
        elif rate in ('24000/1001','24','25','30000/1001','30','50','60000/1001','60'):
            args+=['-r:v:0',rate,'-fps_mode:v:0','cfr']
        else:
            raise ValueError('Invalid frame rate.')
        if video=='hevc' and ext!='mkv':
            args+=['-tag:v','hvc1']
    count=len(meta['tracks'])
    if not count or audio=='none':
        args+=['-an']
        count=0
    else:
        if d['track']=='all':
            args+=['-map','0:a']
        else:
            index=int(d['track'])
            if not 0<=index<count:
                raise ValueError('Invalid audio track.')
            args+=['-map',f'0:a:{index}']
            count=1
        args+=['-c:a',audio]
        if audio!='copy':
            rate=d.get('sample','48000')
            if rate not in ('source','44100','48000','96000'):
                raise ValueError('Invalid sample rate.')
            if rate!='source':
                args+=['-ar',rate]
            if d.get('stereo'):
                args+=['-ac','2']
            if audio=='aac':
                args+=['-b:a','256k']
    if d.get('subs'):
        if ext!='mkv':
            raise ValueError('Select MKV to copy subtitles.')
        args+=['-map','0:s?','-c:s','copy']
    if ext!='mkv':
        args+=['-movflags','+faststart']
    return ext,args,count
