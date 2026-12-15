"""Settings shared by desktop launchers and local web tools."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from resolve_presence import DEFAULT_APP_ID

LIB = Path(__file__).resolve().parent
FIELDS = {
    'video-remove-borders': 'ENCODER QUALITY OUT_DIR FFMPEG FFPROBE',
    'resolve-convert': 'PCM_BITS VIDEO_TARGET CONTAINER SUBS CFR_RATE OUT_DIR OUT_SUFFIX FFMPEG FFPROBE',
    'image-to-png': 'OUT_DIR',
}


def cli_settings(tool):
    """Use the same trusted Bash files and environment precedence as the CLI."""
    fields = FIELDS[tool].split()
    script = r'''
source "$1" || exit 1
shift
tool_name=$1
shift
mt_load_config "$tool_name" "$@" >&2
for field in "$@"; do printf '%s\0' "${!field-}"; done
'''
    raw = subprocess.check_output(['bash','-c',script,'settings',str(LIB/'common.sh'),tool,*fields],
                                  stdin=subprocess.DEVNULL)
    return dict(zip(fields, raw.decode().split('\0')))


def presence_path():
    base = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home()/'.config')
    return base/'resolve-discord-presence'/'portable.json'


def load_settings():
    try:
        settings = json.loads(presence_path().read_text())
    except (OSError, ValueError):
        return {}
    return settings if isinstance(settings, dict) else {}


def presence_defaults():
    saved = load_settings()
    return dict(app_id=str(saved.get('app_id') or DEFAULT_APP_ID),
                image_key=saved.get('image_key') or '',
                hide_project=bool(saved.get('hide_project', False)))


def save_settings(settings):
    app_id = str(settings['app_id']).strip() or DEFAULT_APP_ID
    if not re.fullmatch(r'[0-9]{1,25}', app_id):
        raise ValueError('Enter a numeric Discord Application ID.')
    path = presence_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    saved = load_settings()
    saved.update(app_id=app_id, image_key=settings['image_key'].strip(),
                 hide_project=bool(settings['hide_project']))
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as f:
        json.dump(saved, f)
    Path(f.name).replace(path)
    return presence_defaults()


EXPORT_KEYS = ('default', 'ai', 'downloader', 'download_audio', 'scenepack', 'video', 'studio', 'image', 'background', 'audio', 'crop', 'convert', 'resolve', 'png', 'trim', 'cover', 'square')


def folders_file():
    return presence_path().parents[1]/'media-tools'/'web-folders.json'


def load_folders():
    try:
        saved = json.loads(folders_file().read_text())
    except FileNotFoundError:
        saved = {}
    if not isinstance(saved, dict) or any(not isinstance(v, str) for v in saved.values()):
        raise ValueError('Invalid web-folders.json')
    return {key: saved.get(key, '') for key in EXPORT_KEYS}


def check_folder(value):
    folder = Path(value).expanduser()
    if not folder.is_absolute() or not folder.is_dir() or not os.access(folder, os.W_OK | os.X_OK):
        raise ValueError(f'Choose an existing writable folder using an absolute path or ~/ — {value}')
    if any(part.startswith(('.frameconvert-', '.framecut-', '.media-tools-'))
           for part in folder.resolve().parts):
        raise ValueError('Choose a permanent folder outside temporary working directories.')
    return str(folder)


def save_folders(values):
    if not isinstance(values, dict) or set(values) != set(EXPORT_KEYS):
        raise ValueError('Reload export settings and try again.')
    folders = {k: check_folder(v) if v else '' for k,v in values.items()}
    path = folders_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as tmp:
        json.dump(folders, tmp, indent=2)
    Path(tmp.name).replace(path)
    return folders


def web_folder(tool):
    paths = load_folders()
    return paths[tool] or paths['default']


def destination(tool, source, configured='', temporary=False, choose=False):
    """Return None for a one-off folder prompt, including drops without a default."""
    if choose:
        return None
    saved = web_folder(tool)
    if saved:
        return Path(check_folder(saved))
    if temporary:
        return None
    return Path(configured).expanduser() if configured else source.parent
