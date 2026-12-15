"""Model lifecycle with tiny offline assets; no real weights or media collection."""
import hashlib
import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'lib/dashboard'))
import ai_models as models

class Models(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        env=patch.dict(os.environ,XDG_STATE_HOME=str(self.root/'state'));env.start();self.addCleanup(env.stop)
        data=b'permitted model fixture';self.spec=dict(name='fixture.bin',bytes=len(data),sha256=hashlib.sha256(data).hexdigest(),url='https://example.com/fixture')
        p=patch.dict(models.CATALOG,fixture=dict(name='Fixture',files=[self.spec]));p.start();self.addCleanup(p.stop)
    def test_install_verify_reuse_and_uninstall(self):
        class Response(io.BytesIO):status=200;headers={}
        with patch('ai_models.urlopen',return_value=Response(b'permitted model fixture')):
            with self.assertRaises(ValueError):models.install('fixture',False)
            models.install('fixture',True)
        path=models.require('fixture');self.assertEqual(path,models.root()/'fixture')
        external=self.root/'external';external.mkdir();(external/'fixture.bin').write_bytes(b'permitted model fixture')
        models.adopt('fixture',external);models.uninstall('fixture');self.assertTrue((external/'fixture.bin').exists())
        # Unregistering an external adoption never deletes its files.
        models.uninstall('fixture');self.assertFalse((path/'fixture.bin').exists())
    def test_invalid_content_space_and_preferences(self):
        class Response(io.BytesIO):status=200;headers={}
        with patch('ai_models.urlopen',return_value=Response(b'x'*self.spec['bytes'])):
            with self.assertRaisesRegex(ValueError,'integrity'):models.install('fixture',True)
        with patch('ai_models.shutil.disk_usage',return_value=type('Space',(),{'free':0})()):
            with self.assertRaisesRegex(ValueError,'storage'):models.install('fixture',True)
        with self.assertRaises(ValueError):models.settings({'backend':'cuda'})
        models.settings({'threads':2});self.assertEqual(models.settings()['threads'],2)

if __name__=='__main__':unittest.main()
