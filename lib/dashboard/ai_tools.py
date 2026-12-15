"""Local AI workspace adapter; optional downloads and inference use shared workers."""
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import uuid
import ai_models as models


def api(d,manager=None,pick=None):
    action=d['action']
    if action=='inspect':
        path=Path(d['path']).expanduser().resolve(strict=True)
        if not path.is_file():raise ValueError('Choose a regular media file')
        if path.suffix.lower() in ('.png','.jpg','.jpeg','.webp','.tif','.tiff'):
            from PIL import Image
            with Image.open(path) as image:return dict(kind='image',path=str(path),width=image.width,height=image.height,mode=image.mode)
        import audio
        return dict(kind='media',path=str(path),**audio.inspect(path))
    if action=='models':return models.catalog()
    if action=='settings':
        if d.get('values') and manager and any(j['tool']=='ai' and j['status'] in ('queued','running') for j in manager.all()):raise ValueError('Finish or cancel AI jobs before changing runtime/model settings')
        return models.settings(d.get('values'))
    if action=='adopt':return models.adopt(d['key'],d['path'])
    if action=='uninstall':return models.uninstall(d['key'])
    if action=='verify':return dict(path=str(models.require(d['key'])),message='Pinned integrity checks passed')
    if action=='pick':return dict(path=pick('--getopenfilename',Path.home()))
    if action=='pick_folder':return dict(path=pick('--getexistingdirectory',Path.home()))
    if action=='model_install':
        if d.get('confirm') is not True:raise ValueError('Review model size/licence before installation')
        if d['key'] not in models.CATALOG:raise ValueError('Unknown model')
        return manager.submit('ai',dict(action=action,key=d['key'],confirm=True),models.home())
    raise ValueError('Unknown AI action')


def process(d,work,report):
    if d['action']=='model_install':return models.install(d['key'],d.get('confirm'),report)
    raise ValueError('Unknown AI worker action')
