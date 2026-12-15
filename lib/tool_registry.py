"""Validated, shipped dashboard definitions. No external discovery or installation."""
import copy
import importlib
import json
from pathlib import Path
import re

CATALOGUE = Path(__file__).with_name('dashboard') / 'modules.json'
ADAPTERS = {'frameconvert', 'framecut', 'workspace', 'media', 'desktop', 'internal'}
VIEWS = {'iframe', 'utility', 'alias', 'internal'}
FIELDS = {'id', 'name', 'description', 'icon', 'category', 'navigation', 'view', 'url',
          'adapter', 'route', 'queue', 'exporter', 'export_folder', 'dependencies',
          'folder_order', 'transport', 'selector', 'alias', 'redirect', 'backend', 'page', 'serve', 'handoff', 'pause', 'assets'}
BOOLS = {'navigation', 'route', 'queue', 'exporter', 'export_folder', 'redirect', 'serve', 'pause'}


def _fail(context, message):
    raise ValueError(f'Module registry {context}: {message}')


def _local_file(value):
    return isinstance(value, str) and bool(re.fullmatch(r'[A-Za-z0-9_-]+\.(html|js)', value))


class Registry:
    def __init__(self, document):
        if not isinstance(document, dict) or set(document) != {'schema_version','categories','modules'}:
            _fail('document', 'expected schema_version, categories and modules')
        if type(document['schema_version']) is not int or document['schema_version'] != 1:
            _fail('document', 'unsupported schema_version (expected 1)')
        if not isinstance(document['categories'], list) or not isinstance(document['modules'], list):
            _fail('document', 'categories and modules must be lists')
        self.categories = copy.deepcopy(document['categories'])
        categories = set()
        for category in self.categories:
            if not isinstance(category, dict) or set(category) != {'id','name','color'}:
                _fail('category', 'expected id, name and color')
            id = category['id']
            if not isinstance(id,str) or not re.fullmatch(r'[a-z][a-z0-9_-]*',id):
                _fail('category', 'invalid ID')
            if id in categories:
                _fail(id, 'duplicate category ID')
            if not isinstance(category['name'],str) or not category['name'].strip():
                _fail(id, 'category name must be nonempty')
            if not isinstance(category['color'],str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',category['color']):
                _fail(id, 'category color must be #RRGGBB')
            categories.add(id)
        self.modules = copy.deepcopy(document['modules'])
        self._by_id = {}
        for module in self.modules:
            if not isinstance(module,dict):
                _fail('definition', 'must be an object')
            id = module.get('id')
            if not isinstance(id,str) or not re.fullmatch(r'[a-z][a-z0-9_-]*',id):
                _fail('definition', f'invalid tool ID {id!r}')
            if id in self._by_id:
                _fail(id, 'duplicate tool ID')
            unknown = set(module)-FIELDS
            if unknown:
                _fail(id, 'unknown fields: '+', '.join(sorted(unknown)))
            for field in ('name','description','icon','url','view','adapter'):
                if not isinstance(module.get(field),str) or (field!='icon' and not module[field].strip()):
                    _fail(id, f'{field} must be a nonempty string')
            if module['adapter'] not in ADAPTERS or module['view'] not in VIEWS:
                _fail(id, 'unknown adapter or view')
            if module['url'] != '/'+id+'/':
                _fail(id, f'url must be /{id}/ (stable route namespace)')
            for field in BOOLS:
                if field in module and type(module[field]) is not bool:
                    _fail(id, f'{field} must be boolean')
                module.setdefault(field,False)
            if 'folder_order' in module and (type(module['folder_order']) is not int or module['folder_order']<0):
                _fail(id, 'folder_order must be a nonnegative integer')
            if module['navigation'] and not module['route']:
                _fail(id, 'navigation requires a registered route')
            if module['queue'] and module['adapter'] in ('desktop','internal'):
                _fail(id, 'queue requires a processing adapter')
            if module.get('transport') not in (None,'media','video'):
                _fail(id, 'transport must be media or video')
            if 'selector' in module and (not isinstance(module['selector'],str) or not module['selector'].strip()):
                _fail(id, 'selector must be a nonempty label')
            if module.get('category') is not None and (not isinstance(module['category'],str) or module['category'] not in categories):
                _fail(id, 'unknown category')
            if module['navigation'] and (not module.get('category') or module['view'] in ('alias','internal')):
                _fail(id, 'navigation requires a category and an iframe or utility view')
            if module['view']=='alias' and not isinstance(module.get('alias'),str):
                _fail(id, 'alias view requires an alias target')
            if module['view']=='iframe' and module['adapter'] not in ('workspace','frameconvert','framecut'):
                _fail(id, 'iframe view requires a workspace or video adapter')
            if module['adapter']=='workspace' and module['view']!='iframe':
                _fail(id, 'workspace adapter requires iframe view')
            if module['adapter']=='workspace':
                if not isinstance(module.get('backend'),str) or not re.fullmatch(r'[a-z][a-z0-9_]*',module['backend']):
                    _fail(id, 'workspace backend must be a local Python module name')
                if not _local_file(module.get('page')) or not module['page'].endswith('.html'):
                    _fail(id, 'workspace page must be a local HTML filename')
            if module.get('handoff') not in (None,'accept','load','analyse'):
                _fail(id, 'handoff must be accept, load or analyse')
            assets=module.get('assets',{})
            if not isinstance(assets,dict) or any(not _local_file(k) or not _local_file(v) for k,v in assets.items()):
                _fail(id, 'assets must map local filenames to local filenames')
            dependencies=module.get('dependencies',[])
            if not isinstance(dependencies,list):
                _fail(id, 'dependencies must be a list')
            for dep in dependencies:
                if not isinstance(dep,dict) or set(dep) != {'kind','name','optional'}:
                    _fail(id, 'dependencies require kind, name and optional')
                if not isinstance(dep['kind'],str) or dep['kind'] not in ('command','python','model') or not isinstance(dep['name'],str) or not re.fullmatch(r'[A-Za-z0-9_.-]+',dep['name']) or type(dep['optional']) is not bool:
                    _fail(id, 'invalid dependency kind, name or optional flag')
                if dep['kind']=='model' and dep['name']!='u2net':
                    _fail(id, 'unknown model diagnostic (only u2net is supported)')
            self._by_id[id]=module
        for module in self.modules:
            if 'alias' in module and (module['view']!='alias' or module['alias'] not in self._by_id or self._by_id[module['alias']]['view'] in ('alias','internal')):
                _fail(module['id'], 'alias must target a concrete dashboard tool')

    @classmethod
    def load(cls, path=CATALOGUE):
        try:
            registry = cls(json.loads(Path(path).read_text()))
            for module in registry.modules:
                if module['adapter']=='workspace':
                    resources = [module['page'], module['backend']+'.py', *module.get('assets',{}).values()]
                    for resource in resources:
                        if not (Path(path).parent/resource).is_file():
                            _fail(module['id'], 'missing shipped resource: '+resource)
            return registry
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f'Module registry {path}: {exc}') from exc

    def get(self, id):
        try:
            return self._by_id[id]
        except KeyError:
            raise ValueError(f'Unknown tool ID: {id}') from None

    def ids(self, *, adapter=None, route=None):
        return tuple(m['id'] for m in self.modules
                     if (adapter is None or m['adapter']==adapter) and (route is None or m['route']==route))

    @property
    def folder_keys(self):
        ordered=sorted((m for m in self.modules if m['export_folder']),key=lambda m:m.get('folder_order',1000000))
        return ('default', *(m['id'] for m in ordered))

    def backend(self, id):
        return importlib.import_module(self.get(id)['backend'])

    def payload(self, *, availability=False):
        modules=copy.deepcopy(self.modules)
        if availability:
            from dashboard import system_info
            for module in modules:
                checks=[dict(dep, **system_info.dependency_status(dep)) for dep in module.get('dependencies',[])]
                module['availability']=dict(available=all(c['available'] or c['optional'] for c in checks),
                                            dependencies=checks, scope='Prerequisites only; no inference or hardware verification')
        return dict(schema_version=1,categories=copy.deepcopy(self.categories),modules=modules,
                    export_folders=list(self.folder_keys))


REGISTRY = Registry.load()
