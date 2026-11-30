import hashlib
import io
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
LINUX = 'x86_64-unknown-linux-gnu'
MAC = 'aarch64-apple-darwin'


class Installer(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.dist = Path(work.name)
        self.command('uname', 'case "$1" in -s) echo "$SYS";; -m) echo "$ARCH";; esac')
        self.command('sysctl', 'echo "$TRANSLATED"')
        self.command('curl', 'for url do case "$url" in https://*) cp "$DIST/${url##*/}" archive.tar.gz || exit 1;; esac; done')

    def command(self, name, script):
        exe = self.dist / name
        exe.write_text('#!/bin/sh\n' + script + '\n')
        exe.chmod(0o755)

    def archive(self, host):
        name = f'plenty-manager-1.2.3-{host}'
        archive = self.dist / (name + '.tar.gz')
        with tarfile.open(archive, 'w:gz') as tar:
            body = f'#!/bin/sh\ntest "$1" = setup && echo {host}\n'.encode()
            entry = tarfile.TarInfo(name + '/plenty-manager')
            entry.size = len(body)
            entry.mode = 0o755
            tar.addfile(entry, io.BytesIO(body))
        return archive

    def render(self):
        subprocess.run([sys.executable, ROOT/'scripts/render-installers.py', '1.2.3', self.dist], check=True)

    def install(self, system, arch, translated='0'):
        env = os.environ | dict(PATH=f"{self.dist}:{os.environ['PATH']}", SYS=system,
                                ARCH=arch, TRANSLATED=translated, DIST=str(self.dist))
        return subprocess.run(['sh', self.dist/'install.sh'], env=env, capture_output=True, text=True)

    def test_selection_unavailable_hosts_and_corrupt_archive(self):
        self.archive(LINUX)
        self.render()
        self.assertNotEqual(self.install('Darwin', 'arm64').returncode, 0)
        mac = self.archive(MAC)
        self.render()
        for system, arch, translated, host in [('Linux', 'x86_64', '0', LINUX),
                                               ('Darwin', 'arm64', '0', MAC),
                                               ('Darwin', 'x86_64', '1', MAC)]:
            result = self.install(system, arch, translated)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(host, result.stdout)
        self.assertNotEqual(self.install('Darwin', 'x86_64').returncode, 0)
        mac.write_bytes(b'wrong')
        self.assertNotEqual(self.install('Darwin', 'arm64').returncode, 0)

    def test_mac_archive_can_be_qualified_independently(self):
        self.archive(MAC)
        self.render()
        self.assertEqual(self.install('Darwin', 'arm64').returncode, 0)
        linux = self.install('Linux', 'x86_64')
        self.assertNotEqual(linux.returncode, 0)
        self.assertIn('no archive', linux.stderr)

    def test_windows_installer_requires_its_versioned_archive(self):
        self.archive(LINUX)
        self.render()
        installer = self.dist/'install.ps1'
        self.assertFalse(installer.exists())
        (self.dist/'plenty-manager-1.2.3-x86_64-pc-windows-msvc.zip').write_bytes(b'fixture')
        self.render()
        self.assertIn(hashlib.sha256(b'fixture').hexdigest(), installer.read_text())
        self.assertNotIn('@VERSION@', installer.read_text())

    def test_windows_archive_can_be_qualified_independently(self):
        archive = self.dist/'plenty-manager-1.2.3-x86_64-pc-windows-msvc.zip'
        archive.write_bytes(b'windows fixture')
        self.render()
        self.assertIn(hashlib.sha256(archive.read_bytes()).hexdigest(),
                      (self.dist/'install.ps1').read_text())
        self.assertFalse((self.dist/'install.sh').exists())
