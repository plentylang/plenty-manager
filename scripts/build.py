#!/usr/bin/env python3
"""Build locally with an explicit compiler; never downloads or publishes."""
import argparse
import codecs
import filecmp
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def installed_manager(compiler):
    resolved = compiler.resolve(strict=True)
    if resolved.name == 'plenty-manager':
        return resolved
    # Windows setup installs identical executables under each command name.
    if os.name == 'nt' and resolved.name.lower() == 'plenty.exe':
        manager = resolved.with_name('plenty-manager.exe')
        if manager.is_file() and filecmp.cmp(resolved, manager, shallow=False):
            return manager
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--compiler', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    probes = parser.add_mutually_exclusive_group()
    probes.add_argument('--probe-macos', action='store_true',
                        help='build a native Apple Silicon compatibility probe')
    probes.add_argument('--probe-windows', action='store_true',
                        help='build a native Windows x64 compatibility probe')
    args = parser.parse_args()
    # The proxy dispatches by argv[0], including when it is a Unix symlink.
    compiler = args.compiler.absolute()
    manager = installed_manager(compiler)
    report = subprocess.check_output([compiler, '--version'], text=True).strip()
    host = 'aarch64-apple-darwin' if args.probe_macos else 'x86_64-unknown-linux-gnu'
    if args.probe_windows:
        host = 'x86_64-pc-windows-msvc'
    match = re.fullmatch(rf'plenty (\d+\.\d+\.\d+) \({re.escape(host)}\)', report)
    if not match:
        parser.error(f'expected a native {host} compiler, got {report!r}')
    build_env = None
    payload = compiler
    if manager:
        # Pin the proxy for both inspection and compilation, even if the
        # default or the project's pin changes after the version check.
        version = match[1]
        build_env = os.environ | {'PLENTY_TOOLCHAIN': version}
        selection = subprocess.check_output([manager, 'show'], env=build_env).rstrip(b'\r\n')
        prefix = f'version: {version} source: PLENTY_TOOLCHAIN executable: '.encode('ascii')
        suffix = b' installed: True'
        if not selection.startswith(prefix) or not selection.endswith(suffix):
            parser.error('could not identify the installed compiler from plenty-manager show')
        # Path.to_string() escapes quotes, backslashes and non-printable bytes.
        raw_path, _ = codecs.escape_decode(selection[len(prefix):-len(suffix)])
        payload = Path(os.fsdecode(raw_path))
        if not payload.is_absolute() or not payload.is_file():
            parser.error(f'plenty-manager reported a missing or invalid compiler path: {payload!r}')
    compiler_sha256 = hashlib.sha256(payload.read_bytes()).hexdigest()
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='plenty-manager-build-') as directory:
        source = Path(directory) / 'src'
        shutil.copytree(ROOT / 'src', source)
        module = source / 'release_source.plenty'
        module.write_text(module.read_text().replace('"unreleased Command.exec prerequisite"', json.dumps(report))
                          .replace('"x86_64-unknown-linux-gnu"', json.dumps(host)))
        output = args.out.resolve() / ('plenty-manager.exe' if args.probe_windows else 'plenty-manager')
        subprocess.run([compiler, '--compile', source/'main.plenty', '-o', output], check=True, env=build_env)
        if args.probe_windows:
            shutil.copyfile(output, args.out / 'plenty-manager-init.exe')
        metadata = dict(compiler=report, compiler_sha256=compiler_sha256,
                        manager_sha256=hashlib.sha256(output.read_bytes()).hexdigest(),
                        release_repository='plentylang/plenty', host=host)
        (args.out/'build.json').write_text(json.dumps(metadata, indent=2)+'\n')


if __name__ == '__main__':
    main()
