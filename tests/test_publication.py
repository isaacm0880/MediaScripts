"""Publication on filesystems that refuse hard links must still avoid overwrite."""
import errno
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'lib/dashboard'))
import jobs


class Publication(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.stage=self.root/'.media-tools-test';self.stage.mkdir()
        self.source=self.stage/'film-cropped.mkv';self.source.write_bytes(b'complete encoded media')

    def test_unsupported_hardlinks(self):
        for code in [errno.EPERM,errno.EOPNOTSUPP,errno.ENOSYS,errno.EMLINK]:
            with self.subTest(errno=code):
                self.source.write_bytes(b'complete encoded media')
                with patch.object(jobs.os,'link',side_effect=OSError(code,'unsupported')):
                    output=Path(jobs.publish(self.source,self.root))
                self.assertEqual(output.read_bytes(),b'complete encoded media')
                self.assertFalse(self.source.exists())
                output.unlink()

    def test_existing_file_directory_and_symlink(self):
        existing=self.root/self.source.name;existing.write_bytes(b'keep original')
        directory=self.root/'film-cropped (1).mkv';directory.mkdir()
        link=self.root/'film-cropped (2).mkv';link.symlink_to(existing)
        with patch.object(jobs.os,'link',side_effect=OSError(errno.EPERM,'unsupported')):
            output=Path(jobs.publish(self.source,self.root))
        self.assertEqual(output.name,'film-cropped (3).mkv')
        self.assertEqual(existing.read_bytes(),b'keep original')
        self.assertTrue(directory.is_dir());self.assertTrue(link.is_symlink())
        self.assertEqual(output.read_bytes(),b'complete encoded media')

    def test_racing_destination_is_preserved(self):
        rename=jobs._rename_noreplace
        def race(source,target):
            if target.name==self.source.name:target.write_bytes(b'racing writer')
            rename(source,target)
        with patch.object(jobs.os,'link',side_effect=OSError(errno.EPERM,'unsupported')),patch.object(jobs,'_rename_noreplace',side_effect=race):
            output=Path(jobs.publish(self.source,self.root))
        self.assertEqual((self.root/self.source.name).read_bytes(),b'racing writer')
        self.assertEqual(output.name,'film-cropped (1).mkv')

    def test_concurrent_publication(self):
        second=self.root/'.media-tools-second';second.mkdir()
        other=second/self.source.name;other.write_bytes(b'second encoded media')
        with patch.object(jobs.os,'link',side_effect=OSError(errno.EPERM,'unsupported')),ThreadPoolExecutor(max_workers=2) as pool:
            outputs=list(pool.map(lambda source:Path(jobs.publish(source,self.root)),[self.source,other]))
        self.assertEqual(len(set(outputs)),2)
        self.assertEqual({p.read_bytes() for p in outputs},{b'complete encoded media',b'second encoded media'})

    def test_failed_rename_preserves_source(self):
        with patch.object(jobs.os,'link',side_effect=OSError(errno.EPERM,'unsupported')),patch.object(jobs,'_rename_noreplace',side_effect=PermissionError(errno.EACCES,'denied')):
            with self.assertRaises(PermissionError):jobs.publish(self.source,self.root)
        self.assertEqual(self.source.read_bytes(),b'complete encoded media')
        self.assertFalse((self.root/self.source.name).exists())


if __name__=='__main__':unittest.main()
