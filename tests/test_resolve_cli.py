"""Drive the real terminal prompts with a pseudo-terminal and synthetic clips."""
import os
from pathlib import Path
import pty
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = str(ROOT / 'bin/resolve-convert')
REUSE = 'Apply these same settings to the remaining videos? [Y/n]'
PLAN = 'Proceed with this plan?'
MENU = 'Choose [1-5]'


class ResolveCLI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.files = ['first clip.mp4', 'second (clip).mp4', 'third.mp4']
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=s=320x180:d=0.4',
                        '-f','lavfi','-i','sine=d=0.4','-c:v','libx264','-c:a','aac',
                        self.files[0]], cwd=self.folder, check=True)
        for name in self.files[1:]:
            shutil.copy(self.folder/self.files[0], self.folder/name)

    def interact(self, files, keys, expected=0):
        master, slave = pty.openpty()
        try:
            with subprocess.Popen(['bash',SCRIPT,*files],cwd=self.folder,stdin=slave,
                                  stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                                  env=dict(os.environ, HOME=str(self.folder),
                                           XDG_CONFIG_HOME=str(self.folder))) as proc:
                os.write(master,keys.encode())
                try:
                    data = proc.communicate(timeout=20)[0].decode(errors='replace')
                except subprocess.TimeoutExpired:
                    proc.kill()
                    self.fail(proc.communicate()[0].decode(errors='replace')[-1200:])
                self.assertEqual(proc.returncode,expected,data[-1200:])
                return data
        finally:
            os.close(master)
            os.close(slave)

    def outputs(self):
        return sorted(p.name for p in self.folder.glob('* - Resolve.mov'))

    def test_single_enter_and_no(self):
        for answer in ('n','N'):
            log=self.interact(self.files[:1],'1\n'+answer+'\n')
            self.assertNotIn(REUSE,log)
            self.assertFalse(self.outputs())
        log=self.interact(self.files[:1],'1\n\n')
        self.assertNotIn(REUSE,log)
        self.assertEqual(self.outputs(),['first clip - Resolve.mov'])

    def test_dolphin_batch_enter(self):
        desktop=(ROOT/'desktops/media-tools-resolve-convert.desktop').read_text()
        self.assertIn('resolve-convert --pause %F',desktop)
        log=self.interact(['--pause',*self.files],'1\n\n\n\n')
        for prompt in (MENU,PLAN,REUSE):
            self.assertEqual(log.count(prompt),1)
        self.assertEqual(len(self.outputs()),3)

    def test_individual(self):
        log=self.interact(self.files,'1\ny\nN\n1\nn\n1\n\n')
        self.assertEqual(log.count(REUSE),1)
        self.assertEqual(log.count(MENU),3)
        self.assertEqual(log.count(PLAN),3)
        self.assertEqual(self.outputs(),['first clip - Resolve.mov','third - Resolve.mov'])

    def test_invalid_middle_file(self):
        log=self.interact([self.files[0],'missing.mp4',self.files[2]],'1\n\ny\n',1)
        self.assertEqual(log.count(MENU),1)
        self.assertEqual(len(self.outputs()),2)
        self.assertIn('failed: 1',log)

    def test_batch_auto_container(self):
        subprocess.run(['ffmpeg','-v','error','-i',self.files[0],'-c:v','libvpx-vp9',
                        '-c:a','libopus','other.webm'],cwd=self.folder,check=True)
        log=self.interact([self.files[0],'other.webm'],'1\n\n\n')
        self.assertNotIn('Choose [1-2]',log)
        self.assertEqual(len(self.outputs()),1)
        self.assertTrue((self.folder/'other - Resolve.mkv').is_file())
