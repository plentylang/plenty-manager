"""Native integration against signed local fixtures; never contacts the network."""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import time
import unittest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

ROOT = Path(__file__).resolve().parents[1]
COMPILER = os.environ['PLENTY_MANAGER_COMPILER']
HOST = 'x86_64-unknown-linux-gnu'


class Manager(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = tempfile.TemporaryDirectory(prefix='manager qualification ü ')
        cls.base = Path(cls.work.name)
        cls.source = cls.base / 'source'
        shutil.copytree(ROOT / 'src', cls.source)
        cls.key = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
        public = cls.key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        cls.catalog = cls.base / 'catalog.json'
        (cls.source / 'trust.plenty').write_text(
            'pub const fixture_transport: bool = True\n'
            'pub const artifact_prefix: str = \"\"\n'
            f'pub const endpoint: str = {json.dumps(str(cls.catalog), ensure_ascii=False)}\n'
            'pub const key_id: str = "fixture-only"\n'
            'pub const public_key: bytes = b"' + ''.join(f'\\x{b:02x}' for b in public) + '"\n'
            'pub const build_compiler: str = "test compiler"\n')
        cls.manager = cls.base / 'plenty-manager'
        subprocess.run([COMPILER, '--fast-compile', '--compile', str(cls.source / 'main.plenty'), '-o', str(cls.manager)], check=True)
        cls.artifacts = []
        for version in ('0.1.0', '0.2.0'):
            cls.artifacts.append(cls.archive(version))
        cls.sign()
        (cls.base / 'plenty').symlink_to(cls.manager)
        (cls.base / 'plentyc').symlink_to(cls.manager)

    @classmethod
    def tearDownClass(cls):
        cls.work.cleanup()

    @classmethod
    def archive(cls, version, hostile=None):
        dest = cls.base / f'{version}.tar.gz'
        root = f'plenty-{version}-{HOST}'
        with tarfile.open(dest, 'w:gz', format=tarfile.GNU_FORMAT) as archive:
            data = (f'#!/bin/sh\ncase "$1" in\n'
                    '--sleep) sleep 2;;\n'
                    '--nested) exec plenty --version;;\n'
                    '--raw) shift; printf "%s" "$1";;\n'
                    '--exit) exit 43;;\n'
                    f'*) printf "compiler {version} %s\\n" "$PLENTY_TOOLCHAIN";;\nesac\n').encode()
            for name, content in [('bin/plenty', data), ('bin/plentyc', data),
                                  ('bin/libplenty_dataframe_v1.so', b'fixture'),
                                  ('bin/libplenty_linalg_v1.so', b'fixture')]:
                info = tarfile.TarInfo(f'{root}/{name}')
                info.size = len(content)
                info.mode = 0o755
                archive.addfile(info, io.BytesIO(content))
            if hostile:
                info = tarfile.TarInfo(hostile)
                info.size = 1
                archive.addfile(info, io.BytesIO(b'x'))
        content = dest.read_bytes()
        return dict(version=version, host=HOST, url=str(dest), size=len(content), sha256=hashlib.sha256(content).hexdigest())

    @classmethod
    def sign(cls, sequence=1, expires=None, artifacts=None, key=None):
        payload = json.dumps(dict(schema=1, sequence=sequence, expires=expires or int(time.time()) + 3600,
                                  artifacts=artifacts or cls.artifacts), separators=(',', ':')).encode()
        cls.catalog.write_text(json.dumps(dict(key_id='fixture-only', payload=base64.b64encode(payload).decode(),
                                               signature=base64.b64encode((key or cls.key).sign(payload)).decode())))

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=self.base, prefix='home ü ')
        self.home = Path(self.temp.name) / 'manager'
        self.env = os.environ | {'PLENTY_MANAGER_HOME': str(self.home), 'PATH': f'{self.base}:/usr/bin:/bin'}
        self.env.pop('PLENTY_TOOLCHAIN', None)
        self.sign()

    def tearDown(self):
        self.temp.cleanup()

    def run_manager(self, *args, executable=None, cwd=None, env=None, success=True):
        result = subprocess.run([executable or self.manager, *args], env=env or self.env, cwd=cwd or self.base,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if success:
            self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))
        else:
            self.assertNotEqual(result.returncode, 0)
        return result

    def install_both(self):
        self.run_manager('install', '0.1.0')
        self.run_manager('install', '0.2.0')
        self.run_manager('default', '0.1.0')

    def test_side_by_side_selection_and_native_arguments(self):
        self.install_both()
        project = Path(self.temp.name) / 'project ü'
        member = project / 'member'
        member.mkdir(parents=True)
        (project / 'plenty-toolchain.toml').write_text('[toolchain]\nversion="0.2.0"\n')
        self.assertIn(b'compiler 0.2.0', self.run_manager('--version', executable=self.base/'plenty', cwd=member).stdout)
        self.assertIn(b'compiler 0.1.0', self.run_manager('--version', executable=self.base/'plenty').stdout)
        self.assertIn(b'compiler 0.1.0', self.run_manager('run', '0.1.0', '--', 'plenty', '--version', cwd=member).stdout)
        self.assertIn(b'compiler 0.1.0', self.run_manager('--version', executable=self.base/'plenty', cwd=member,
                                                      env=self.env | {'PLENTY_TOOLCHAIN': '0.1.0'}).stdout)
        self.assertEqual(self.run_manager('run', '0.2.0', '--', 'plentyc', '--raw', b'raw\xff').stdout, b'raw\xff')
        self.assertIn(b'compiler 0.1.0', self.run_manager('run', '0.1.0', '--', 'plenty', '--nested', cwd=member).stdout)
        result = self.run_manager('run', '0.1.0', '--', 'plenty', '--exit', success=False)
        self.assertEqual(result.returncode, 43)
        (member / 'plenty-toolchain.toml').write_text('[toolchain]\nversion="0.1.0"\n')
        self.assertIn(b'compiler 0.1.0', self.run_manager('--version', executable=self.base/'plenty', cwd=member).stdout)
        # No catalog exists: every dispatch/inspection path still works offline.
        self.catalog.unlink()
        self.run_manager('show', cwd=member)
        self.run_manager('list')
        self.run_manager('run', '0.1.0', '--', 'plenty', '--version')

    def test_strict_pins_invalid_override_missing_installation(self):
        self.install_both()
        project = Path(self.temp.name) / 'project'
        project.mkdir()
        pin = project / 'plenty-toolchain.toml'
        for text in ('[toolchain]\nversion="stable"', '[toolchain]\nversion="0.2.0"\nother=true',
                     '[toolchain]\nversion="00.2.0"', '[toolchain]\nversion="0.2.0"\nversion="0.1.0"'):
            pin.write_text(text)
            self.run_manager('--version', executable=self.base/'plenty', cwd=project, success=False)
        pin.write_text('[toolchain]\nversion="0.3.0"')
        self.assertIn(b'install 0.3.0', self.run_manager('--version', executable=self.base/'plenty', cwd=project, success=False).stderr)
        self.run_manager('--version', executable=self.base/'plenty', env=self.env | {'PLENTY_TOOLCHAIN':'stable'}, success=False)
        self.run_manager('run', '0.1.0', '--', 'sh', success=False)

    def test_update_remove_and_running_lease(self):
        self.run_manager('update')
        self.assertIn(b'0.2.0', self.run_manager('show').stdout)
        self.run_manager('install', '0.1.0')
        self.assertIn(b'0.2.0', self.run_manager('show').stdout)
        self.run_manager('remove', '0.2.0', success=False)
        running = subprocess.Popen([self.manager, 'run', '0.1.0', '--', 'plenty', '--sleep'], env=self.env)
        try:
            time.sleep(0.15)
            self.run_manager('remove', '0.1.0', success=False)
        finally:
            running.wait(timeout=5)
        self.run_manager('remove', '0.1.0')
        self.run_manager('run', '0.1.0', '--', 'plenty', success=False)

    def test_signature_expiry_replay_and_archive_corruption(self):
        self.run_manager('install', '0.1.0')
        self.sign(sequence=2)
        self.run_manager('install', '0.1.0')
        self.sign(sequence=1)
        self.run_manager('update', success=False)
        self.sign(sequence=3, expires=int(time.time())-1)
        self.run_manager('update', success=False)
        self.sign(sequence=3, key=Ed25519PrivateKey.generate())
        self.run_manager('update', success=False)
        self.sign(sequence=3)
        archive = Path(self.artifacts[1]['url'])
        saved = archive.read_bytes()
        try:
            archive.write_bytes(saved[:-5] + b'xxxxx')
            self.run_manager('update', success=False)
        finally:
            archive.write_bytes(saved)
        self.assertFalse((self.home/'toolchains'/f'0.2.0-{HOST}').exists())

    def test_native_setup_and_install_without_compiler_rust_or_python_on_path(self):
        self.env['PATH'] = ''
        self.run_manager('setup')
        installed_manager = self.home / 'bin' / 'plenty-manager'
        self.run_manager('install', '0.1.0', executable=installed_manager)
        self.run_manager('default', '0.1.0', executable=installed_manager)
        self.assertIn(b'compiler 0.1.0', self.run_manager('--version', executable=self.home/'bin'/'plenty').stdout)

    def test_concurrent_installs_converge_and_interrupted_update_keeps_default(self):
        children = [subprocess.Popen([self.manager, 'install', '0.1.0'], env=self.env,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(2)]
        for child in children:
            out, error = child.communicate(timeout=10)
            self.assertEqual(child.returncode, 0, error)
        self.run_manager('default', '0.1.0')
        fifo = Path(self.temp.name) / 'blocked archive'
        os.mkfifo(fifo)
        held = os.open(fifo, os.O_RDWR | os.O_NONBLOCK)
        artifacts = [dict(item) for item in self.artifacts]
        artifacts[1]['url'] = str(fifo)
        self.sign(sequence=2, artifacts=artifacts)
        updating = subprocess.Popen([self.manager, 'update'], env=self.env,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                records = list(self.home.glob('state-*'))
                if any(json.loads(record.read_text())['catalog_sequence'] == 2 for record in records):
                    break
                self.assertIsNone(updating.poll())
                time.sleep(0.01)
            else:
                self.fail('update never persisted verified catalog')
            updating.kill()
            updating.communicate(timeout=5)
        finally:
            if updating.poll() is None:
                updating.kill()
                updating.communicate()
            os.close(held)
        self.assertIn(b'0.1.0', self.run_manager('show').stdout)
        self.run_manager('recover')
        self.assertFalse((self.home/'toolchains'/f'0.2.0-{HOST}').exists())

    def test_duplicate_archive_entries_unknown_fields_and_unsupported_host(self):
        duplicate = self.archive('0.3.0', f'plenty-0.3.0-{HOST}/bin/plenty')
        self.sign(sequence=1, artifacts=[duplicate])
        self.run_manager('install', '0.3.0', success=False)
        alternate = dict(self.artifacts[0], host='aarch64-unknown-linux-gnu', url='/missing-download')
        self.sign(sequence=2, artifacts=[alternate])
        self.assertIn(b'no matching release', self.run_manager('update', success=False).stderr)
        envelope = json.loads(self.catalog.read_text())
        envelope['unexpected'] = True
        self.catalog.write_text(json.dumps(envelope))
        self.run_manager('update', success=False)

    def test_release_catalog_helper_and_unconfigured_native_build(self):
        import sys
        release = Path(self.temp.name) / f'plenty-0.1.0-{HOST}.tar.gz'
        shutil.copyfile(self.artifacts[0]['url'], release)
        payload = Path(self.temp.name) / 'payload.json'
        subprocess.run([sys.executable, ROOT/'scripts'/'catalog.py', 'payload', '--archive', release,
                        '--base-url', 'https://distribution.example.invalid/releases/', '--sequence', '1',
                        '--expires', str(int(time.time())+3600), '--out', payload], check=True)
        decoded = json.loads(payload.read_bytes())
        self.assertEqual(decoded['artifacts'][0]['sha256'], self.artifacts[0]['sha256'])
        signature = Path(self.temp.name) / 'signature'
        signature.write_bytes(self.key.sign(payload.read_bytes()))
        envelope = Path(self.temp.name) / 'envelope.json'
        subprocess.run([sys.executable, ROOT/'scripts'/'catalog.py', 'envelope', '--payload', payload,
                        '--signature', signature, '--key-id', 'fixture-only', '--out', envelope], check=True)
        wrapped = json.loads(envelope.read_bytes())
        self.key.public_key().verify(base64.b64decode(wrapped['signature']), base64.b64decode(wrapped['payload']))
        output = Path(self.temp.name) / 'production build'
        subprocess.run([sys.executable, ROOT/'scripts'/'build.py', '--compiler', COMPILER, '--out', output], check=True)
        receipt = json.loads((output/'build.json').read_text())
        self.assertFalse(receipt['trust_configured'])
        self.assertEqual(receipt['manager_sha256'], hashlib.sha256((output/'plenty-manager').read_bytes()).hexdigest())
        self.assertIn(b'authentication is not configured', self.run_manager('install', '0.1.0',
                      executable=output/'plenty-manager', success=False).stderr)

    def test_hostile_archive_and_recovery(self):
        bad = self.archive('0.3.0', '../escape')
        self.sign(artifacts=self.artifacts+[bad])
        self.run_manager('install', '0.3.0', success=False)
        self.assertFalse((self.home/'escape').exists())
        self.run_manager('recover')
        self.assertFalse(list((self.home/'toolchains').glob('.install-*')))


if __name__ == '__main__':
    unittest.main()
