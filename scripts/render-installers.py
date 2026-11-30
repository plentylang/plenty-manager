"""Render version-specific installers from the archives qualified for publication."""
import argparse
import hashlib
from pathlib import Path
import re

SCRIPTS = Path(__file__).resolve().parent
LINUX = 'x86_64-unknown-linux-gnu'
MAC = 'aarch64-apple-darwin'
WINDOWS = 'x86_64-pc-windows-msvc'


def render(version, dist):
    if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', version):
        raise ValueError('expected a numeric release version')
    digests = {}
    for target in (LINUX, MAC, WINDOWS):
        extension = 'zip' if target == WINDOWS else 'tar.gz'
        archive = dist / f'plenty-manager-{version}-{target}.{extension}'
        if archive.is_file():
            with archive.open('rb') as source:
                digests[target] = hashlib.file_digest(source, 'sha256').hexdigest()
    if not digests:
        raise ValueError('no supported manager archive in release directory')
    if WINDOWS not in digests and (dist / 'install.ps1').exists():
        raise ValueError('stale Windows installer in release directory')
    if LINUX in digests or MAC in digests:
        text = (SCRIPTS / 'install.sh.in').read_text()
        (dist / 'install.sh').write_text(text.replace('@VERSION@', version)
                                         .replace('@LINUX_SHA256@', digests.get(LINUX, ''))
                                         .replace('@MAC_SHA256@', digests.get(MAC, '')))
    elif (dist / 'install.sh').exists():
        raise ValueError('stale shell installer in release directory')
    if WINDOWS in digests:
        text = (SCRIPTS / 'install.ps1.in').read_text()
        (dist / 'install.ps1').write_text(text.replace('@VERSION@', version)
                                          .replace('@SHA256@', digests[WINDOWS]))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('version')
    parser.add_argument('dist', type=Path)
    args = parser.parse_args()
    render(args.version, args.dist)
