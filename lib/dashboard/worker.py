"""Isolated process group. Only the queue publishes files from this workspace."""

import json
from pathlib import Path
import sys

import audio
import studio
import music
import images
from server import apps, MEDIA, export
from tool_registry import REGISTRY


def emit(value):
    print(json.dumps(value), flush=True)


def process(tool, data, work):
    def progress(percent):
        emit(dict(percent=percent))

    if tool=='ai':
        import ai_tools,ai_models
        pixel_actions=('upscale_image','upscale_video','interpolate')
        needs_pillow=data['action'] in pixel_actions or data['action']=='workflow' and any(step.get('action') in pixel_actions for step in data.get('steps',[]))
        runtime=ai_models.worker_python() if needs_pillow else sys.executable
        if Path(runtime).absolute()!=Path(sys.executable).absolute():
            import subprocess
            proc=subprocess.Popen([runtime,str(Path(__file__).with_name('ai_runtime.py')),str(work)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
            proc.stdin.write(json.dumps(data)+'\n');proc.stdin.close();result={}
            for line in proc.stdout:
                result=json.loads(line)
                if 'percent' in result:emit(result)
            if proc.wait():raise ValueError('Isolated AI worker stopped unexpectedly')
            return result
        return ai_tools.process(data,work,progress)
    if tool=='video':
        import video_tools
        return video_tools.process(data,work,progress)
    if tool=='scenepack':
        import scenepack
        import scene_models
        if (data['action']=='characters' or data.get('engine')=='pyscenedetect') and Path(scene_models.python()).absolute()!=Path(sys.executable).absolute():
            import subprocess
            proc=subprocess.Popen([scene_models.python(),str(Path(__file__).with_name('scene_runtime.py')),str(work)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
            proc.stdin.write(json.dumps(data)+'\n');proc.stdin.close()
            result={}
            for line in proc.stdout:
                result=json.loads(line)
                if 'percent' in result:emit(result)
            if proc.wait():raise ValueError('Optional scene runtime stopped unexpectedly')
            return result
        return scenepack.process(data,work,progress)
    if tool=='music':
        if data['action']=='recover':
            import music_recovery
            return music_recovery.recover(data)
        if data['action']=='enrichment_scan':
            import music_enrich
            return music_enrich.scan(data['paths'],progress,data.get('online',False),data.get('low',500))
        if data['action']=='scan':return dict(output='',**music.scan(data['path'],progress))
        return music.execute(data['id'])
    if tool in ("image", "background"):
        out = images.render(tool, Path(data["path"]), data, work, progress)
        return dict(output=str(out))
    if tool == "studio":
        return studio.render(data,work,progress)
    if tool == "audio":
        return audio.process(Path(data["path"]), data, work, progress)
    if tool in MEDIA:
        result = export(tool, data, work)
        files = [p for p in work.iterdir() if p.is_file()]
        if files:
            return dict(output=str(files[0]))
        return dict(output="", message=result["message"])
    definition = REGISTRY.get(tool)
    if definition['adapter']=='workspace' and definition['queue']:
        return REGISTRY.backend(tool).process(data, work, progress)
    app = apps[tool]
    if tool == "crop":
        return app.process(data, "queue", work, progress)
    return app.handle(data, work, progress)


if __name__ == "__main__":
    try:
        job = json.loads(sys.stdin.readline())
        emit(process(job["tool"], job["data"], Path(sys.argv[1])))
    except Exception as exc:
        emit(dict(error=str(exc) or "Export failed."))
