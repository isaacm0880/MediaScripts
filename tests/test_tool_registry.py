"""Phase 8A catalogue validation and extension-contract checks; no media/model access."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'lib'))
from tool_registry import CATALOGUE, REGISTRY, Registry
from dashboard import system_info


class Definitions(unittest.TestCase):
    def document(self):
        return json.loads(CATALOGUE.read_text())

    def test_existing_ids_navigation_aliases_and_folders(self):
        self.assertEqual(set(REGISTRY.ids(route=True)),set('ai downloader video scenepack music convert resolve crop studio image background audio png trim cover square queue keyboard presence settings'.split()))
        self.assertEqual([[m['id'] for m in REGISTRY.modules if m['navigation'] and m['category']==c['id']]
                          for c in REGISTRY.categories],
                         [['ai','downloader','scenepack','video','crop','convert'],
                          ['image','background','trim','cover'],['music','studio','audio'],['presence']])
        for old,target in [('resolve','convert'),('png','image'),('square','cover'),('keyboard','presence')]:
            self.assertEqual(REGISTRY.get(old)['alias'],target)
        self.assertEqual(set(REGISTRY.folder_keys),set('default ai downloader download_audio scenepack video studio image background audio crop convert resolve png trim cover square'.split()))

    def test_duplicate_and_invalid_definitions(self):
        mutations=[('duplicate tool ID',lambda d:d['modules'].append(copy.deepcopy(d['modules'][0]))),
                   ('unknown category',lambda d:d['modules'][0].update(category='absent')),
                   ('unknown category',lambda d:d['modules'][0].update(category=[])),
                   ('unknown adapter',lambda d:d['modules'][0].update(adapter='external')),
                   ('invalid tool ID',lambda d:d['modules'][0].update(id='../escape')),
                   ('local HTML',lambda d:d['modules'][0].update(page='../escape.html')),
                   ('alias must target',lambda d:next(m for m in d['modules'] if m['id']=='resolve').update(alias='missing')),
                   ('must be boolean',lambda d:d['modules'][0].update(queue='yes')),
                   ('invalid dependency',lambda d:d['modules'][0]['dependencies'][0].update(kind=[])),
                   ('duplicate category',lambda d:d['categories'].append(copy.deepcopy(d['categories'][0])))]
        for message,mutate in mutations:
            with self.subTest(message=message):
                document=self.document();mutate(document)
                with self.assertRaisesRegex(ValueError,message):Registry(document)
        with self.assertRaisesRegex(ValueError,'Unknown tool ID'):REGISTRY.get('absent')
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'invalid.json';path.write_text('{')
            with self.assertRaisesRegex(ValueError,'Module registry'):Registry.load(path)

    def test_missing_dependencies_are_reported_without_execution(self):
        with patch.object(system_info.shutil,'which',return_value=None), \
                patch.object(system_info,'model',return_value=None), \
                patch('importlib.util.find_spec',return_value=None), \
                patch.object(system_info.subprocess,'run') as execute:
            payload=REGISTRY.payload(availability=True)
            modules={m['id']:m for m in payload['modules']}
            self.assertFalse(modules['convert']['availability']['available'])
            self.assertFalse(modules['background']['availability']['available'])
            self.assertFalse(modules['music']['availability']['available'])
            self.assertTrue(modules['settings']['availability']['available'])
            execute.assert_not_called()
        # An optional missing picker must not make the core converter unavailable.
        with patch.object(system_info.shutil,'which',side_effect=lambda n:None if n=='kdialog' else '/fixture/'+n), \
                patch.object(system_info,'model',return_value=None):
            converted=next(m for m in REGISTRY.payload(availability=True)['modules'] if m['id']=='convert')
            self.assertTrue(converted['availability']['available'])
            picker=next(d for d in converted['availability']['dependencies'] if d['name']=='kdialog')
            self.assertFalse(picker['available']);self.assertTrue(picker['optional'])
