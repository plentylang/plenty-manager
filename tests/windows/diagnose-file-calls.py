import os, subprocess, sys, tempfile
from pathlib import Path
cc = Path(sys.argv[1]).resolve()
ops = {
    'raw': '''f = open("data", "r")?
print(f.readable()?)?
print(f.tell()?)?
print(f.read()?)?''',
    'stream': '''f = io.open_path(&path.from_text("data")?, "r")?
print(f.file.readable()?)?
print(f.file.tell()?)?
print(f.file.read()?)?''',
    'bytes': '''mut f = open("data", "r")?
mut b = buffers.with_capacity(128)?
b.resize(128, 0u8)?
print("before read")?
print(b.read_file(&mut f, 0, 128)?)?''',
    'reader': '''mut f = io.open_path(&path.from_text("data")?, "r")?
mut b = buffers.with_capacity(128)?
b.resize(128, 0u8)?
print("before read")?
print(f.read(&mut b, 0, 128)?)?''',
    'writer': '''mut f = io.open_path(&path.from_text("out")?, "w")?
print("before write")?
print(f.write(b"setup")?)?
f.close()?''',
    'copy': '''mut f = io.open_path(&path.from_text("data")?, "r")?
mut b = buffers.with_capacity(128)?
b.resize(128, 0u8)?
n = f.read(&mut b, 0, 128)?
print("read", n)?
mut dst = buffers.empty()?
dst.extend(&b[:n])?
print("copied", dst.len())?''',
    'full': Path('tests/windows/setup-files.plenty').read_text(),
}
with tempfile.TemporaryDirectory() as work:
    os.chdir(work)
    Path('data').write_text('hello')
    for n, body in ops.items():
        prog = body if n == 'full' else 'import std.fs as fs\nimport std.path as path\nimport std.io as io\nimport std.bytes as buffers\n\ndef main() -> Result[(), IoError | AllocError | io.StreamError]:\n    '+body.replace('\n','\n    ')+'\n    Ok(())\n'
        Path('test.plenty').write_text(prog,encoding='utf-8')
        for flags in ([], ['--fast-compile']):
            Path('probe 🪟.txt').unlink(missing_ok=True)
            print(n, flags, flush=True)
            if subprocess.run([cc,*flags,'--compile','test.plenty','-o','test.exe']).returncode == 0:
                print('exit', subprocess.run([Path('test.exe').resolve()]).returncode,flush=True)
