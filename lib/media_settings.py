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
    'video-remove-borders': 'ENCODER QUALITY OUT_DIR FFMPEG FFPROBE LIMIT',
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


from tool_registry import REGISTRY

EXPORT_KEYS = REGISTRY.folder_keys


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


class WebModuleDisabled(ValueError):
    """Web availability is independent of CLI/runtime dependency availability."""


def modules_file():
    return folders_file().with_name('web-modules.json')


def module_preferences():
    """Missing/new IDs default on; retain unknown future IDs when saving."""
    try:
        document = json.loads(modules_file().read_text())
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise ValueError('Cannot read web-modules.json: '+str(exc)) from exc
    if (not isinstance(document,dict) or document.get('schema_version') != 1
            or not isinstance(document.get('enabled'),dict)
            or any(not isinstance(k,str) or type(v) is not bool for k,v in document['enabled'].items())):
        raise ValueError('Invalid web-modules.json; repair the module preferences file.')
    return document['enabled']


def module_controllable(definition):
    return definition['route'] and definition['view'] != 'internal'


def module_state(id, preferences):
    definition = REGISTRY.get(id)
    enabled = preferences.get(id,True) if module_controllable(definition) else True
    blocked = None if enabled else id
    target = definition.get('alias')
    if not blocked and target and not preferences.get(target,True):
        blocked = target
    return dict(enabled=enabled, web_enabled=blocked is None, disabled_by=blocked,
                controllable=module_controllable(definition))


def set_module_enabled(id, enabled):
    import fcntl
    definition = REGISTRY.get(id)
    if type(enabled) is not bool:
        raise ValueError('Module enabled must be boolean.')
    if not module_controllable(definition):
        raise ValueError('Core dashboard, Settings and queue/history must remain accessible.')
    path = modules_file()
    path.parent.mkdir(parents=True,exist_ok=True)
    # Merge one switch under a cross-process lock; never rewrite tool settings.
    with path.with_suffix('.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        preferences = module_preferences()
        preferences[id] = enabled
        temporary = None
        try:
            with tempfile.NamedTemporaryFile('w',dir=path.parent,delete=False) as output:
                temporary = Path(output.name)
                json.dump(dict(schema_version=1,enabled=preferences),output,indent=2)
            temporary.replace(path)
        finally:
            if temporary:
                temporary.unlink(missing_ok=True)


def require_web_module(id):
    definition = REGISTRY.get(id)
    if not module_controllable(definition):
        return
    try:
        state = module_state(id,module_preferences())
    except ValueError as exc:
        raise WebModuleDisabled(str(exc)+' Open Modules settings for details.') from exc
    if not state['web_enabled']:
        name = REGISTRY.get(state['disabled_by'])['name']
        raise WebModuleDisabled(f'{definition["name"]} is disabled for the web dashboard'+
                                (f' because {name} is disabled.' if state['disabled_by'] != id else '.')+
                                ' Re-enable it in Settings → Modules. Existing jobs continue.')


def web_registry(*, availability=False):
    payload = REGISTRY.payload(availability=availability)
    try:
        preferences = module_preferences()
        payload['modules_error'] = ''
    except ValueError as exc:
        # Keep core UI/settings/history accessible even if preferences are damaged.
        preferences = {m['id']:False for m in REGISTRY.modules if module_controllable(m)}
        payload['modules_error'] = str(exc)
    for definition in payload['modules']:
        definition.update(module_state(definition['id'],preferences))
    return payload
