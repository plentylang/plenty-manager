#!/usr/bin/env python3
"""Build locally with an explicit compiler; never downloads or publishes."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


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
    compiler = args.compiler.resolve(strict=True)
    report = subprocess.check_output([compiler, '--version'], text=True).strip()
    host = 'aarch64-apple-darwin' if args.probe_macos else 'x86_64-unknown-linux-gnu'
    if args.probe_windows:
        host = 'x86_64-pc-windows-msvc'
    if not re.fullmatch(rf'plenty \d+\.\d+\.\d+ \({re.escape(host)}\)', report):
        parser.error(f'expected a native {host} compiler, got {report!r}')
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='plenty-manager-build-') as directory:
        source = Path(directory) / 'src'
        shutil.copytree(ROOT / 'src', source)
        module = source / 'release_source.plenty'
        module.write_text(module.read_text().replace('"unreleased Command.exec prerequisite"', json.dumps(report))
                          .replace('"x86_64-unknown-linux-gnu"', json.dumps(host)))
        output = args.out.resolve() / ('plenty-manager.exe' if args.probe_windows else 'plenty-manager')
        subprocess.run([compiler, '--compile', source/'main.plenty', '-o', output], check=True)
        if args.probe_windows:
            shutil.copyfile(output, args.out / 'plenty-manager-init.exe')
        metadata = dict(compiler=report, compiler_sha256=hashlib.sha256(compiler.read_bytes()).hexdigest(),
                        manager_sha256=hashlib.sha256(output.read_bytes()).hexdigest(),
                        release_repository='plentylang/plenty', host=host)
        (args.out/'build.json').write_text(json.dumps(metadata, indent=2)+'\n')


if __name__ == '__main__':
    main()
