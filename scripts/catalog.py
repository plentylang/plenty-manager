#!/usr/bin/env python3
"""Generate an immutable catalog payload or wrap an externally signed payload.

Signing is an explicit offline maintainer operation. No private keys are read,
created, copied or published by this tool. Ed25519 signs the exact payload bytes.
"""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import re
import time
from urllib.parse import urlsplit

PATTERN = re.compile(r'plenty-((?:0|[1-9][0-9]{0,8})\.(?:0|[1-9][0-9]{0,8})\.(?:0|[1-9][0-9]{0,8}))-(x86_64-unknown-linux-gnu)\.tar\.gz')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    payload = commands.add_parser('payload')
    payload.add_argument('--archive', type=Path, action='append', required=True)
    payload.add_argument('--base-url', required=True)
    payload.add_argument('--sequence', type=int, required=True)
    payload.add_argument('--expires', type=int, required=True)
    payload.add_argument('--out', type=Path, required=True)
    envelope = commands.add_parser('envelope')
    envelope.add_argument('--payload', type=Path, required=True)
    envelope.add_argument('--signature', type=Path, required=True)
    envelope.add_argument('--key-id', required=True)
    envelope.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    if args.command == 'payload':
        url = urlsplit(args.base_url)
        if url.scheme != 'https' or not url.netloc or url.username or url.password or url.query or url.fragment or not args.base_url.endswith('/'):
            parser.error('base-url must be an HTTPS directory without credentials/query/fragment')
        if args.sequence < 1 or not int(time.time()) < args.expires <= int(time.time()) + 2678400:
            parser.error('positive sequence and expiry within 31 days required')
        artifacts = []
        identities = set()
        for path in args.archive:
            match = PATTERN.fullmatch(path.name)
            if not match:
                parser.error(f'unsupported archive identity: {path.name}')
            version, host = match.groups()
            if (version,host) in identities:
                parser.error('duplicate archive identity')
            identities.add((version,host))
            if not 0 < path.stat().st_size <= 536870912:
                parser.error('archive outside 1..512 MiB')
            with path.open('rb') as source:
                digest = hashlib.file_digest(source, 'sha256').hexdigest()
            artifacts.append(dict(version=version,host=host,url=args.base_url+path.name,size=path.stat().st_size,sha256=digest))
        data = json.dumps(dict(schema=1,sequence=args.sequence,expires=args.expires,artifacts=artifacts),separators=(',',':')).encode()
        if len(data)>524288:
            parser.error('catalog payload exceeds 512 KiB')
    else:
        payload = args.payload.read_bytes()
        signature = args.signature.read_bytes()
        if len(payload)>524288 or len(signature)!=64 or not re.fullmatch(r'[A-Za-z0-9._-]{1,64}',args.key_id):
            parser.error('invalid payload size, signature length or key ID')
        data = json.dumps(dict(key_id=args.key_id,payload=base64.b64encode(payload).decode(),signature=base64.b64encode(signature).decode()),separators=(',',':')).encode()
    args.out.write_bytes(data)


if __name__ == '__main__':
    main()
