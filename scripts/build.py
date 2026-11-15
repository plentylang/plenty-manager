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
    args = parser.parse_args()
    compiler = args.compiler.resolve(strict=True)
    report = subprocess.check_output([compiler, '--version'], text=True).strip()
    if not re.fullmatch(r'plenty \d+\.\d+\.\d+ \(x86_64-unknown-linux-gnu\)', report):
        parser.error('only native Linux x86_64 GNU manager builds are admitted')
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='plenty-manager-build-') as directory:
        source = Path(directory) / 'src'
        shutil.copytree(ROOT / 'src', source)
        module = source / 'release_source.plenty'
        module.write_text(module.read_text().replace('"unreleased Command.exec prerequisite"', json.dumps(report)))
        output = args.out.resolve() / 'plenty-manager'
        subprocess.run([compiler, '--compile', source/'main.plenty', '-o', output], check=True)
        metadata = dict(compiler=report, compiler_sha256=hashlib.sha256(compiler.read_bytes()).hexdigest(),
                        manager_sha256=hashlib.sha256(output.read_bytes()).hexdigest(),
                        release_repository='plentylang/plenty', host='x86_64-unknown-linux-gnu')
        (args.out/'build.json').write_text(json.dumps(metadata, indent=2)+'\n')


if __name__ == '__main__':
    main()
