"""Verify startup and proxy selection without an installed compiler."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib


def main(manager):
    build = json.loads(manager.with_name("build.json").read_text())
    project = Path(__file__).resolve().parents[2] / "plenty.toml"
    version = tomllib.loads(project.read_text())["package"]["version"]
    expected = f"plenty-manager {version} {build['host']} built with {build['compiler']}"
    with tempfile.TemporaryDirectory(prefix="manager name check ") as work:
        home = Path(work) / "manager home"
        env = dict(os.environ, PLENTY_MANAGER_HOME=str(home), PLENTY_TOOLCHAIN="invalid")
        banner = subprocess.check_output([manager, "--version"], env=env, text=True)
        if banner.strip() != expected:
            sys.exit(f"Unexpected version banner: {banner!r}")
        for directory in ("locks", "toolchains"):
            if not (home / directory).is_dir():
                sys.exit(f"Missing manager home directory: {directory}")
        for name in ("PLENTY.EXE", "PlentyC.exe"):
            proxy = Path(work) / name
            shutil.copyfile(manager, proxy)
            result = subprocess.run([proxy, "--version"], env=env, capture_output=True, text=True)
            if result.returncode == 0 or "expected an exact MAJOR.MINOR.PATCH" not in result.stderr:
                sys.exit(f"{name} did not select the compiler proxy: {result!r}")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(strict=True))
