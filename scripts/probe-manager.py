"""Exercise manager setup, update and dispatch independently using a published compiler."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def main(manager, bootstrap):
    suffix = '.exe' if os.name == 'nt' else ''
    compiler = bootstrap / 'bin' / ('plenty' + suffix)
    reference = subprocess.check_output([compiler, '--version'], text=True).strip()
    _, version, target = reference.split()
    host = target.strip('()')
    failures = []

    with tempfile.TemporaryDirectory(prefix='manager compatibility ') as work:
        root = Path(work)

        def check(label, home, argv, expected=None):
            print(f'\n--- {label} ---', flush=True)
            env = dict(os.environ, PLENTY_MANAGER_HOME=str(home))
            env.pop('PLENTY_TOOLCHAIN', None)
            result = subprocess.run(argv, cwd=root, env=env, text=True, stdout=subprocess.PIPE)
            print(result.stdout, end='', flush=True)
            if result.returncode or (expected is not None and result.stdout.strip() != expected):
                failures.append(label)
                return False
            return True

        home = root / 'fresh'
        setup = check('setup', home, [manager, 'setup'])
        update = check('update', home, [manager, 'update'])
        if setup and update:
            sample = root / 'hello.plenty'
            sample.write_text('def main() -> Result[(), IoError]:\n    print("manager ok")?\n    Ok(())\n')
            program = root / ('hello' + suffix)
            if check('compile through installed proxy', home,
                     [home / 'bin' / ('plenty' + suffix), '--compile', sample, '-o', program]):
                check('execute compiled program', home, [program], 'manager ok')

        # Supply a known-good compiler independently of setup and download. Use
        # the real compiler to verify that run actually forwards its arguments.
        home = root / 'dispatch'
        installation = home / 'toolchains' / f'{version}-{host}'
        payload = installation / 'payload'
        payload.mkdir(parents=True)
        if os.name == 'nt':
            shutil.copytree(bootstrap, payload / bootstrap.name)
        else:
            (payload / bootstrap.name).symlink_to(bootstrap, target_is_directory=True)
        (installation / 'artifact.json').write_text(json.dumps(dict(
            version=version, host=host, url='', size=0, sha256='')))
        # List must recover the latest immutable journal record and skip hidden stages.
        (home / 'state-1').write_text(json.dumps(dict(sequence=1, default='')))
        (home / 'state-2').write_text(json.dumps(dict(sequence=2, default=version)))
        (home / 'toolchains' / '.install-partial').mkdir()
        check('list installed toolchains and recover journal default', home,
              [manager, 'list'], f'{version}-{host}\ndefault: {version}')
        check('explicit dispatch to published compiler', home,
              [manager, 'run', version, '--', 'plenty', '--version'], reference)

    if failures:
        sys.exit('Failed compatibility checks: ' + ', '.join(failures))


if __name__ == '__main__':
    main(Path(sys.argv[1]).resolve(strict=True), Path(sys.argv[2]).resolve(strict=True))
