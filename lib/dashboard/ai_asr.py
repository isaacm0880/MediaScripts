"""CPU ASR adapters for already verified local models; offline-only model loading."""
import json
import os
from pathlib import Path
import sys


def transcribe(kind,model,audio,output,language,translate,threads):
    os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1';os.environ['CUDA_VISIBLE_DEVICES']=''
    model=Path(model);lines=[];detected=language;precise=False
    if kind=='whisper-ct2-large':
        from faster_whisper import WhisperModel
        if not all((model/name).is_file() for name in ('config.json','model.bin','tokenizer.json','vocabulary.json')):raise ValueError('Complete local CTranslate2 model/tokenizer required; automatic downloads are disabled')
        engine=WhisperModel(str(model),device='cpu',compute_type='int8',cpu_threads=int(threads),num_workers=1,local_files_only=True)
        import soundfile as sf
        samples,rate=sf.read(audio,dtype='float32')
        if rate!=16000:raise ValueError('ASR input must be 16 kHz mono PCM')
        segments,info=engine.transcribe(samples,language=None if language=='auto' else language,task='translate' if translate=='1' else 'transcribe',word_timestamps=True,beam_size=1,best_of=1,vad_filter=False)
        detected=info.language
        for segment in segments:
            tokens=[dict(text=w.word,id=0,offsets={'from':round(w.start*1000),'to':round(w.end*1000)}) for w in segment.words or []]
            lines.append(dict(text=segment.text,offsets={'from':round(segment.start*1000),'to':round(segment.end*1000)},tokens=tokens));precise|=bool(tokens)
    elif kind=='whisper-onnx-tiny':
        import sherpa_onnx,soundfile as sf
        recognizer=sherpa_onnx.OfflineRecognizer.from_whisper(encoder=str(model/'tiny-encoder.int8.onnx'),decoder=str(model/'tiny-decoder.int8.onnx'),tokens=str(model/'tiny-tokens.txt'),language='' if language=='auto' else language,task='translate' if translate=='1' else 'transcribe',num_threads=int(threads),provider='cpu',enable_segment_timestamps=True,enable_token_timestamps=True)
        with sf.SoundFile(audio) as recording:
            rate=recording.samplerate;position=0
            while True:
                samples=recording.read(rate*25,dtype='float32')
                if not len(samples):break
                stream=recognizer.create_stream();stream.accept_waveform(rate,samples);recognizer.decode_stream(stream);result=stream.result;detected=result.lang or detected
                if result.timestamps and len(result.timestamps)==len(result.tokens):
                    tokens=[]
                    for i,text in enumerate(result.tokens):
                        a=position+result.timestamps[i];length=result.durations[i] if len(result.durations)>i else .02
                        tokens.append(dict(text=text,id=0,offsets={'from':round(a*1000),'to':round((a+length)*1000)}))
                    lines.append(dict(text=result.text,tokens=tokens));precise=True
                else:
                    for a,length,text in zip(result.segment_timestamps,result.segment_durations,result.segment_texts):lines.append(dict(text=text,offsets={'from':round((position+a)*1000),'to':round((position+a+length)*1000)}))
                position+=len(samples)/rate
    else:raise ValueError('Unknown local ASR backend')
    Path(output).write_text(json.dumps(dict(result={'language':detected},transcription=lines,wordTimingAvailable=precise),ensure_ascii=False),encoding='utf8')


if __name__=='__main__':transcribe(*sys.argv[1:])
