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
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--compiler', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--trust', type=Path, help='reviewed endpoint, artifact_prefix, key_id and public_key_hex JSON; absent means offline-only build')
    args = parser.parse_args()
    compiler = args.compiler.resolve(strict=True)
    report = subprocess.check_output([compiler, '--version'], text=True).strip()
    if not re.fullmatch(r'plenty \d+\.\d+\.\d+ \(x86_64-unknown-linux-gnu\)', report):
        parser.error('only native Linux x86_64 GNU manager builds are admitted')
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='plenty-manager-build-') as directory:
        source = Path(directory) / 'src'
        shutil.copytree(ROOT / 'src', source)
        if args.trust:
            trust = json.loads(args.trust.read_text())
            if set(trust) != {'endpoint', 'artifact_prefix', 'key_id', 'public_key_hex'}:
                parser.error('unknown/missing trust configuration fields')
            for name in ('endpoint', 'artifact_prefix'):
                url = urlsplit(trust[name])
                if url.scheme != 'https' or not url.netloc or url.username or url.password or url.query or url.fragment:
                    parser.error(f'{name} must be an absolute HTTPS URL without credentials, query or fragment')
            if not trust['artifact_prefix'].endswith('/'):
                parser.error('artifact_prefix must end with /')
            if not re.fullmatch(r'[A-Za-z0-9._-]{1,64}', trust['key_id']):
                parser.error('invalid key_id')
            if not re.fullmatch(r'[0-9a-f]{64}', trust['public_key_hex']):
                parser.error('public_key_hex must contain 32 lowercase hex bytes')
            key = ''.join('\\x'+trust['public_key_hex'][i:i+2] for i in range(0,64,2))
            (source/'trust.plenty').write_text(
                'pub const fixture_transport: bool = False\n'
                + ''.join(f'pub const {name}: str = {json.dumps(trust[name])}\n' for name in ('endpoint','artifact_prefix','key_id'))
                + f'pub const public_key: bytes = b"{key}"\n'
                + f'pub const build_compiler: str = {json.dumps(report)}\n')
        if not args.trust:
            module = source / 'trust.plenty'
            module.write_text(module.read_text().replace('"unreleased Command.exec prerequisite"', json.dumps(report)))
        output = args.out.resolve() / 'plenty-manager'
        subprocess.run([compiler, '--compile', source/'main.plenty', '-o', output], check=True)
        metadata = dict(compiler=report, compiler_sha256=hashlib.sha256(compiler.read_bytes()).hexdigest(),
                        manager_sha256=hashlib.sha256(output.read_bytes()).hexdigest(),
                        trust_configured=bool(args.trust), host='x86_64-unknown-linux-gnu')
        (args.out/'build.json').write_text(json.dumps(metadata, indent=2)+'\n')


if __name__ == '__main__':
    main()
