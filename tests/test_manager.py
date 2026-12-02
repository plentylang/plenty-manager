"""Native integration against GitHub release fixtures; never contacts the network."""
import errno
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
COMPILER = os.environ['PLENTY_MANAGER_COMPILER']
# A Linux compiler can also exercise platform-specific package policies with local fixtures.
HOST = os.environ.get('PLENTY_MANAGER_FIXTURE_HOST', 'x86_64-unknown-linux-gnu')
REPOSITORY = 'plentylang/plenty'
API = f'https://api.github.com/repos/{REPOSITORY}/releases'
DOWNLOAD = f'https://github.com/{REPOSITORY}/releases/download'


class Manager(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = tempfile.TemporaryDirectory(prefix='manager qualification ü ')
        cls.base = Path(cls.work.name)
        cls.source = cls.base / 'source'
        shutil.copytree(ROOT / 'src', cls.source)
        cls.fixtures = cls.base / 'responses'
        cls.fixtures.mkdir()
        (cls.source / 'release_source.plenty').write_text(
            f'pub const host: str = "{HOST}"\n'
            'pub const fixture_transport: bool = True\n'
            f'pub const fixture_directory: str = {json.dumps(str(cls.fixtures), ensure_ascii=False)}\n'
            f'pub const repository: str = "{REPOSITORY}"\n'
            'pub const build_compiler: str = "test compiler"\n', encoding='utf-8')
        cls.manager = cls.base / ('plenty-manager.exe' if os.name == 'nt' else 'plenty-manager')
        subprocess.run([COMPILER, '--fast-compile', '--compile', str(cls.source / 'main.plenty'), '-o', str(cls.manager)], check=True)
        cls.artifacts = []
        for version in ('0.1.0', '0.2.0'):
            cls.artifacts.append(cls.archive(version))
        cls.publish()
        if os.name != 'nt':
            (cls.base / 'plenty').symlink_to(cls.manager)
            (cls.base / 'plentyc').symlink_to(cls.manager)

    @classmethod
    def tearDownClass(cls):
        cls.work.cleanup()

    @classmethod
    def archive(cls, version, hostile=None):
        dest = cls.base / f'{version}.tar.gz'
        root = f'plenty-{version}-{HOST}'
        if HOST == 'x86_64-pc-windows-msvc':
            dest = cls.base / f'{version}.zip'
            with zipfile.ZipFile(dest, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
                for name in ('plenty.exe', 'plentyc.exe', 'plenty_dataframe_v1.dll'):
                    archive.writestr(f'{root}/bin/{name}', name.encode())
                if hostile:
                    archive.writestr(hostile, b'x')
        else:
            with tarfile.open(dest, 'w:gz', format=tarfile.GNU_FORMAT) as archive:
                data = (f'#!/bin/sh\ncase "$1" in\n'
                        '--sleep) sleep 2;;\n'
                        '--nested) exec plenty --version;;\n'
                        '--raw) shift; printf "%s" "$1";;\n'
                        '--exit) exit 43;;\n'
                        f'*) printf "compiler {version} %s\\n" "$PLENTY_TOOLCHAIN";;\nesac\n').encode()
                engines = (['libplenty_dataframe_v1.dylib'] if HOST == 'aarch64-apple-darwin'
                           else ['libplenty_dataframe_v1.so', 'libplenty_linalg_v1.so'])
                for name, content in [('bin/plenty', data), ('bin/plentyc', data),
                                      *((f'bin/{engine}', b'fixture') for engine in engines)]:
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
    def response(cls, url, content):
        dest = cls.fixtures / hashlib.sha256(url.encode()).hexdigest()
        if dest.is_symlink():
            dest.unlink()
        dest.write_bytes(content)
        return dest

    @classmethod
    def publish(cls, artifacts=None, releases=None):
        data = []
        for item in cls.artifacts if artifacts is None else artifacts:
            version = item['version']
            extension = 'zip' if item['host'] == 'x86_64-pc-windows-msvc' else 'tar.gz'
            name = f"plenty-{version}-{item['host']}.{extension}"
            url = f'{DOWNLOAD}/v{version}/{name}'
            release = dict(tag_name=f'v{version}', draft=False, prerelease=False, body='ignored API field',
                           assets=[dict(name=name, size=item['size'], browser_download_url=url),
                                   dict(name=name+'.sha256', size=64+2+len(name)+1,
                                        browser_download_url=url+'.sha256')])
            data.append(release)
            cls.response(url, Path(item['url']).read_bytes())
            marker = "*" if extension == "zip" else " "
            cls.response(url+'.sha256', f"{item['sha256']} {marker}{name}\n".encode())
        if releases is not None:
            data = releases
        cls.response(API+'?per_page=100&page=1', json.dumps(data).encode())
        for release in data:
            cls.response(API+'/tags/'+release['tag_name'], json.dumps(release).encode())
        return data

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=self.base, prefix='home ü ')
        self.home = Path(self.temp.name) / 'manager'
        self.env = os.environ | {'PLENTY_MANAGER_HOME': str(self.home), 'PATH': f'{self.base}:/usr/bin:/bin'}
        self.env.pop('PLENTY_TOOLCHAIN', None)
        self.publish()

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

    @unittest.skipUnless(HOST == 'x86_64-pc-windows-msvc', 'Windows release layout')
    def test_windows_compiler_zip(self):
        self.run_manager('update')
        package = f'plenty-0.2.0-{HOST}'
        installed = self.home / 'toolchains' / f'0.2.0-{HOST}'
        receipt = json.loads((installed / 'artifact.json').read_text())
        self.assertEqual(receipt['url'], f'{DOWNLOAD}/v0.2.0/{package}.zip')
        for name in ('plenty.exe', 'plentyc.exe', 'plenty_dataframe_v1.dll'):
            self.assertEqual((installed / 'payload' / package / 'bin' / name).read_bytes(), name.encode())
        project = Path(self.temp.name) / 'project ü'
        member = project / 'member'
        member.mkdir(parents=True)
        self.assertIn(b'source: default', self.run_manager('show', cwd=member).stdout)
        (project / 'plenty-toolchain.toml').write_text('[toolchain]\nversion="0.1.0"\n', encoding='utf-8')
        selected = self.run_manager('show', cwd=member).stdout.replace(b'\\\\', b'/')
        self.assertIn(b'version: 0.1.0', selected)
        self.assertIn(b'/bin/plenty.exe', selected)
        self.run_manager('install', '0.2.0')
        for member in ('bin/PLENTY.EXE', 'bin/plenty.exe:stream', '../escape'):
            with self.subTest(member=member):
                artifact = self.archive('0.3.0', f'plenty-0.3.0-{HOST}/{member}')
                self.publish([artifact])
                self.run_manager('install', '0.3.0', success=False)
                self.assertFalse((self.home / 'toolchains' / f'0.3.0-{HOST}').exists())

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
        # Release metadata is unavailable: dispatch/inspection still work offline.
        self.response(API+'?per_page=100&page=1', b'not JSON')
        self.run_manager('show', cwd=member)
        self.run_manager('list')
        self.run_manager('run', '0.1.0', '--', 'plenty', '--version')

    def test_dispatch_rejects_linked_receipt_and_installation(self):
        self.run_manager('install', '0.1.0')
        install = self.home / 'toolchains' / f'0.1.0-{HOST}'
        receipt = install / 'artifact.json'
        outside = Path(self.temp.name) / 'valid-receipt.json'
        receipt.rename(outside)
        receipt.symlink_to(outside)
        args = ('run', '0.1.0', '--', 'plenty', '--version')
        self.run_manager(*args, success=False)
        receipt.unlink()
        outside.rename(receipt)
        moved = Path(self.temp.name) / 'real-install'
        install.rename(moved)
        install.symlink_to(moved, target_is_directory=True)
        self.run_manager(*args, success=False)
        install.unlink()
        install.touch()
        self.run_manager(*args, success=False)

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

    def test_github_release_metadata_and_archive_corruption(self):
        self.run_manager('install', '0.1.0')
        self.run_manager('default', '0.1.0')
        # Repeated exact installs work; adjacent checksums are consistency checks.
        self.run_manager('install', '0.1.0')
        self.response(API+'/tags/v0.1.0', b'{"tag_name":"v0.1.0"}')
        self.run_manager('install', '0.1.0', success=False)
        data = self.publish()
        data[1]['assets'][0]['browser_download_url'] = 'https://github.com/another/repo/releases/download/v0.2.0/archive'
        self.publish(releases=data)
        self.assertIn(b'configured GitHub repository', self.run_manager('update', success=False).stderr)
        self.publish()
        url = f'{DOWNLOAD}/v0.2.0/plenty-0.2.0-{HOST}.tar.gz'
        self.response(url, b'corrupt download')
        self.run_manager('update', success=False)
        self.assertFalse((self.home/'toolchains'/f'0.2.0-{HOST}').exists())
        self.assertIn(b'0.1.0', self.run_manager('show').stdout)
        self.publish()
        self.response(url+'.sha256', b'0'*64 + b'  wrong-filename\n')
        self.run_manager('update', success=False)

    def test_update_filters_prereleases_drafts_and_host_assets(self):
        data = self.publish()
        newer = dict(data[1], tag_name='v9.0.0', prerelease=True)
        draft = dict(data[1], tag_name='v8.0.0', draft=True)
        missing = dict(data[1], tag_name='v7.0.0', assets=[])
        invalid = dict(data[1], tag_name='vnot-semver')
        self.publish(releases=[newer, draft, missing, invalid, *reversed(data)])
        self.run_manager('update')
        self.assertIn(b'0.2.0', self.run_manager('show').stdout)
        self.response(API+'/tags/v0.1.0', json.dumps(newer).encode())
        self.run_manager('install', '0.1.0', success=False)
        self.publish(artifacts=[self.artifacts[0]])
        self.assertIn(b'refuses to downgrade', self.run_manager('update', success=False).stderr)

    def test_paginated_release_listing(self):
        data = self.publish()
        page = [dict(data[0], tag_name=f'v0.0.{i}', draft=True) for i in range(100)]
        self.response(API+'?per_page=100&page=1', json.dumps(page).encode())
        self.response(API+'?per_page=100&page=2', json.dumps(data).encode())
        self.run_manager('update')
        self.assertIn(b'0.2.0', self.run_manager('show').stdout)

    def test_setup_refuses_existing_manager_and_removes_unpublished_stage(self):
        bindir = self.home / 'bin'
        bindir.mkdir(parents=True)
        installed = bindir / 'plenty-manager'
        installed.write_bytes(b'existing manager')
        self.run_manager('setup', success=False)
        self.assertEqual(installed.read_bytes(), b'existing manager')
        self.assertEqual(list(bindir.iterdir()), [installed])

    def test_native_setup_and_install_without_compiler_rust_or_python_on_path(self):
        self.env['PATH'] = ''
        setup = self.run_manager('setup').stdout.decode().splitlines()
        self.assertEqual(setup[0], f'Add this directory to PATH: {self.home.resolve() / "bin"}')
        self.assertEqual(setup[-2:], ['plenty-manager update', 'plenty --version'])
        installed_manager = self.home / 'bin' / 'plenty-manager'
        self.run_manager('install', '0.1.0', executable=installed_manager)
        self.run_manager('default', '0.1.0', executable=installed_manager)
        self.assertIn(b'compiler 0.1.0', self.run_manager('--version', executable=self.home/'bin'/'plenty').stdout)

    def assert_escaped_setup_path(self, home, escaped_suffix):
        env = self.env | {'PLENTY_MANAGER_HOME': str(home)}
        first_line = self.run_manager('setup', env=env).stdout.splitlines()[0]
        self.assertTrue(first_line.startswith(b'Add this directory to PATH (escaped display): '), first_line)
        self.assertTrue(first_line.endswith(b'/manager' + escaped_suffix + b'/bin'), first_line)
        self.assertTrue((home / 'bin' / 'plenty').is_file())

    @unittest.skipIf(os.name == 'nt', 'Unix byte paths')
    def test_setup_labels_invalid_utf8_path_as_escaped(self):
        home = self.home.with_name(os.fsdecode(b'manager\xff'))
        try:
            home.mkdir()
        except OSError as error:
            if error.errno in (errno.EILSEQ, errno.EINVAL):
                self.skipTest('filesystem rejects invalid UTF-8 filenames')
            raise
        self.assert_escaped_setup_path(home, br'\xff')

    @unittest.skipIf(os.name == 'nt', 'Unix byte paths')
    def test_setup_labels_control_paths_as_escaped(self):
        for suffix, escaped in [('\n', br'\x0a'), ('\u009b', br'\xc2\x9b'), ('\u2028', br'\xe2\x80\xa8')]:
            with self.subTest(suffix=suffix):
                self.assert_escaped_setup_path(self.home.with_name('manager' + suffix), escaped)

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
        self.publish(artifacts=artifacts)
        response = self.fixtures / hashlib.sha256(f'{DOWNLOAD}/v0.2.0/plenty-0.2.0-{HOST}.tar.gz'.encode()).hexdigest()
        response.unlink()
        response.symlink_to(fifo)
        updating = subprocess.Popen([self.manager, 'update'], env=self.env,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                descriptors = Path(f'/proc/{updating.pid}/fd')
                if any(fd.resolve() == fifo for fd in descriptors.iterdir()):
                    break
                self.assertIsNone(updating.poll())
                time.sleep(0.01)
            else:
                self.fail('update never reached archive read')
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
        self.publish(artifacts=[duplicate])
        self.run_manager('install', '0.3.0', success=False)
        alternate = dict(self.artifacts[0], host='aarch64-unknown-linux-gnu')
        self.publish(artifacts=[alternate])
        self.assertIn(b'no matching stable release', self.run_manager('update', success=False).stderr)
        # Unknown GitHub API fields are accepted; mandatory fields remain typed.
        data = self.publish()
        data[0]['unexpected'] = {'future': [1, 2, 3]}
        self.publish(releases=data)
        self.run_manager('install', '0.1.0')
        data[0]['assets'].append(dict(data[0]['assets'][0]))
        self.publish(releases=data)
        self.assertIn(b'duplicate GitHub release asset', self.run_manager('install', '0.1.0', success=False).stderr)

    def test_release_limits_and_malformed_checksum(self):
        data = self.publish()
        data[0]['assets'][0]['size'] = 536870913
        self.publish(releases=data)
        self.assertIn(b'invalid release asset size', self.run_manager('install', '0.1.0', success=False).stderr)
        self.publish()
        url = f'{DOWNLOAD}/v0.1.0/plenty-0.1.0-{HOST}.tar.gz.sha256'
        self.response(url, b'z'*64 + f'  plenty-0.1.0-{HOST}.tar.gz\n'.encode())
        self.run_manager('install', '0.1.0', success=False)
        page = [dict(data[0], tag_name=f'v0.0.{i}', draft=True) for i in range(100)]
        for number in range(1, 11):
            self.response(API+f'?per_page=100&page={number}', json.dumps(page).encode())
        self.assertIn(b'exceeds 1000', self.run_manager('update', success=False).stderr)

    @unittest.skipUnless(HOST == 'x86_64-unknown-linux-gnu', 'Linux release layout')
    def test_build_with_installed_compiler_proxy(self):
        self.run_manager('setup')
        self.install_both()
        project = Path(self.temp.name) / 'project'
        project.mkdir()
        (project / 'plenty-toolchain.toml').write_text('[toolchain]\nversion="0.2.0"\n')
        release = f'0.2.0-{HOST}'
        compiler = self.home/'toolchains'/release/'payload'/f'plenty-{release}'/'bin/plenty'
        compiler.write_text('#!/bin/sh\n'
                            f'if [ "$1" = --version ]; then echo "plenty 0.2.0 ({HOST})"; exit; fi\n'
                            'test "$1" = --compile && printf "%s" "$PLENTY_TOOLCHAIN" > "$4"\n')
        output = project/'build'
        command = [sys.executable, ROOT/'scripts/build.py', '--compiler', self.home/'bin/plenty', '--out', output]
        subprocess.run(command, cwd=project, env=self.env, check=True)
        receipt = json.loads((output/'build.json').read_text())
        self.assertEqual(receipt['compiler_sha256'], hashlib.sha256(compiler.read_bytes()).hexdigest())
        self.assertEqual((output/'plenty-manager').read_text(), '0.2.0')
        failed = subprocess.run(command + ['--probe-macos'], cwd=project, env=self.env, capture_output=True)
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn(b'expected a native aarch64-apple-darwin compiler', failed.stderr)

    def test_production_native_build_and_https_redirect_policy(self):
        output = Path(self.temp.name) / 'production build'
        subprocess.run([sys.executable, ROOT/'scripts'/'build.py', '--compiler', COMPILER, '--out', output], check=True)
        receipt = json.loads((output/'build.json').read_text())
        self.assertEqual(receipt['release_repository'], REPOSITORY)
        self.assertEqual(receipt['manager_sha256'], hashlib.sha256((output/'plenty-manager').read_bytes()).hexdigest())
        self.assertNotIn('trust_configured', receipt)
        source = self.source/'main.plenty'
        original = source.read_text()
        source.write_text(original[:original.index('def main() ->')] + r'''def main() -> Result[(), Error]:
    for target in ["https://release-assets.githubusercontent.com/file?token=abc", "https://github.com/plentylang/plenty/releases/download/v1.0.0/file", "https://objects.githubusercontent.com/file"]?:
        if not download_url(&target)?:
            return Err(fail("valid asset redirect rejected"))
    for target in ["http://release-assets.githubusercontent.com/file", "https://evil.example/file", "https://github.com.evil.example/file", "https://github.com/other/repo/releases/download/v1.0.0/file", "https://github.com/cjrh/plenty/releases/download/v1.0.0/file", "https://user@github.com/file", "https://github.com:444/file", "https://github.com/file#fragment"]?:
        if download_url(&target)?:
            return Err(fail("invalid asset redirect accepted"))
    Ok(())
''')
        try:
            probe = Path(self.temp.name)/'redirect-policy'
            subprocess.run([COMPILER, '--fast-compile', '--compile', source, '-o', probe], check=True)
            subprocess.run([probe], check=True)
        finally:
            source.write_text(original)

    def test_hostile_archive_and_recovery(self):
        bad = self.archive('0.3.0', '../escape')
        self.publish(artifacts=self.artifacts+[bad])
        self.run_manager('install', '0.3.0', success=False)
        self.assertFalse((self.home/'escape').exists())
        self.run_manager('recover')
        self.assertFalse(list((self.home/'toolchains').glob('.install-*')))


if __name__ == '__main__':
    unittest.main()
