# Plenty toolchain manager

A native manager written in Plenty, with offline compiler proxies, exact project
pins, side-by-side installations, GitHub Releases downloads and confined installation.
Manager v0.1.2 supports Linux x86_64 (glibc 2.28 or newer), Apple Silicon macOS and Windows x64.

Compiler versions come directly from **`plentylang/plenty` GitHub Releases**. The
repository identity and verified system TLS authenticate downloads; no separate
catalog, signing key or metadata publication service is required.

## Release installation

**Windows x64.** Download and run [plenty-manager-init.exe](https://github.com/plentylang/plenty-manager/releases/latest/download/plenty-manager-init.exe). Setup installs the manager and compiler proxies in `%LOCALAPPDATA%\plenty-manager\bin`.

**Linux x86_64 and Apple Silicon macOS.** Run the shell installer.

```sh
curl --proto '=https' --proto-redir '=https' --tlsv1.2 -fsSL https://github.com/plentylang/plenty-manager/releases/latest/download/install.sh | sh
```

The shell installer verifies the archive against its embedded SHA-256 before running setup.

Add the directory printed by setup to PATH. In a terminal with the updated PATH, run `plenty-manager update` to install and select the stable compiler, then `plenty --version` to check it.

On Unix, setup labels the directory as an **escaped display** if its name contains invalid UTF-8, control characters or line separators. If you set `PLENTY_MANAGER_HOME` in your shell, you can add that directory with `export PATH="$PLENTY_MANAGER_HOME/bin:$PATH"`.

## Build and qualification

Linux release builds use the published Plenty 0.9.3 compiler. Its archive digest
is pinned in `scripts/package-release.sh`. For a development build:

```sh
python3 scripts/build.py --compiler /absolute/path/to/plenty --out target/native
PLENTY_MANAGER_COMPILER=/absolute/path/to/plenty python3 -B -m unittest discover -s tests -v
```

For `--compiler`, you can pass the installed `bin/plenty` proxy (`bin/plenty.exe` on Windows). The build uses the toolchain selected in the calling directory and records the selected compiler executable's SHA-256 in `build.json`.

The tests use only Python's standard library. Neither Python, Rust, Cargo nor a
Plenty compiler is needed to run the native manager. The build
receipt records exact compiler/manager SHA-256 identities and compiler version.
The release workflow tests the shell installer on Linux x86_64 and Apple Silicon macOS and qualifies both Windows x64 installers before publishing on a version tag. A manual run checks the same assets without publishing.

### Apple Silicon compatibility check

The `Apple Silicon manager compatibility` workflow builds with the compiler commit pinned in the workflow on a native macOS 15 runner. To repeat the manager checks
on an Apple Silicon Mac, build that compiler checkout with `cargo build --locked --bin plenty`, extract the published compiler as a dispatch fixture, and run:

```sh
bootstrap=/absolute/path/to/plenty-0.9.3-aarch64-apple-darwin
python3 scripts/build.py --probe-macos --compiler /path/to/plenty/target/debug/plenty --out target/probe
python3 scripts/probe-manager.py target/probe/plenty-manager "$bootstrap"
```

The check runs the generated shell installer against the locally built archive, verifies the installed binary and proxies, and runs setup and update in a temporary manager home, compiles and runs
a program through the installed proxy when both succeed, and exercises explicit
dispatch against a separately seeded toolchain. The workflow also runs small
rooted-publication and lock-inheritance examples with the locally built compiler
so they can report failures even when the full manager build fails. A failing
command makes the workflow fail. The release workflow reuses this job and publishes the same archive the installer exercised.

### Windows x64 compatibility check

The Windows workflow builds the compiler revision pinned in
`.github/workflows/windows-compatibility.yml`. It checks that a manager can
read Unicode, empty and missing environment variables. The PowerShell check
packages the manager as a versioned ZIP, verifies that the generated installer
rejects a corrupt download, then installs the intact archive in a temporary
home and verifies all three installed executable hashes. It also checks a
partial-install retry and preservation of a conflicting file.

The Windows qualification build produces `plenty-manager-init.exe` alongside
`plenty-manager.exe`. Launching the init executable without arguments runs setup.
It installs `plenty-manager.exe`, `plenty.exe` and `plentyc.exe` in
`%LOCALAPPDATA%\plenty-manager\bin` and prints the directory to add to PATH.
An absolute `PLENTY_MANAGER_HOME` overrides the install location.

Fresh setup passed on a native Windows x64 runner with both the PowerShell
installer and the standalone init executable. The installed executables matched
the downloaded manager byte for byte. On the native runner, `update` installed
the published Windows x64 compiler ZIP for Plenty 0.9.3. The ZIP fixture also
verified default and project-pin selection in a Unicode directory. The installed
proxy compiled and ran a program, and explicit `plenty-manager run` launched the
published compiler. The foreground launch probe checked argument and stream
forwarding, the compiler's exit status and lock lifetime after proxy termination.

The standalone installer contains the same executable bytes as the manager in the release ZIP. Each has a SHA-256 checksum file. The ZIP also contains the bootstrap compiler revision and hash, manager hash and licenses. The [PowerShell installer](https://github.com/plentylang/plenty-manager/releases/latest/download/install.ps1) downloads and verifies the versioned ZIP before running setup.

To run the checks on x64 Windows, build the pinned compiler with
`cargo build --locked --bin plenty` and extract the published Windows x64
Plenty 0.9.3 compiler as the dispatch fixture. From the manager checkout, run:

```powershell
python scripts/build.py --probe-windows --compiler C:/src/plenty/target/debug/plenty.exe --out target/probe
./tests/qualify-windows-installer.ps1 -Manager target/probe/plenty-manager.exe
python scripts/probe-manager.py target/probe/plenty-manager.exe C:/fixtures/plenty-0.9.3-x86_64-pc-windows-msvc
```

The live check runs setup and update, compiles and executes a sample through
the installed proxy when both succeed, and separately exercises a seeded
compiler.

## Publishing a release

Update the manager version in `plenty.toml` and the version banner in `src/main.plenty`, review the change, and tag the approved commit with the matching `vMAJOR.MINOR.PATCH`. The release workflow packages on glibc 2.28, Apple Silicon macOS and native Windows x64. After all three jobs pass, it verifies the archives and the standalone Windows installer, then renders the bootstrap scripts from the assembled release assets. The shell installer embeds the digests of both Unix archives.
A manual run on a branch builds downloadable test artifacts. Published tags and
assets should be treated as immutable.

## Setup and commands

The installers run setup. To set up a manager extracted from an archive, run `plenty-manager setup`. It copies itself into its
private per-user `bin` directory, installs the `plenty` and `plentyc` proxies,
and prints the directory to add to PATH followed by the commands to install and verify the stable compiler. It never edits shell startup files.
Setup refuses existing names rather than implementing implicit self-update;
manual binary replacement remains the recovery/update route for the manager.

```
plenty-manager install X.Y.Z
plenty-manager list
plenty-manager default X.Y.Z
plenty-manager show
plenty-manager run X.Y.Z -- plenty build
plenty-manager remove X.Y.Z
plenty-manager update
plenty-manager recover
```

Install preserves the default, including an absent default. Update selects the
highest stable exact version admitted for the host, installs it, then atomically
changes the default. It refuses to downgrade an existing default. Remove rejects
the current default and installations with active shared execution leases. It
warns that project pins cannot be enumerated. Recover removes abandoned private
installation stages under the same exclusive mutation lock used by installation.
Lockfiles are permanent names; kernel flock release handles process death without
stale-lock guesses or deleting another process's lockfile.

A project commits:

```toml
[toolchain]
version = "0.8.30"
```

in `plenty-toolchain.toml`. The example is a selection illustration, not a claim
about the versions available in any particular release listing. Selection is
explicit `run`, then `PLENTY_TOOLCHAIN`, nearest pin from cwd upward, then default.
Unknown fields, malformed TOML, missing versions, ranges/channels and leading
zeros fail. Each numeric version part is capped at nine decimal digits. Invalid
higher-priority selections never fall through. Discovery does not follow source
filenames, dependency pins or `--manifest-path`. `package.plenty-version` retains
its minimum-compatibility meaning.

Dispatch, show, list, default and remove do not read release metadata or use networking.
No invocation silently installs anything. Missing selections print the exact
install command. Run accepts only `plenty` and `plentyc`, uses the absolute
installation path, preserves cwd/environment/native argument bytes and streams,
and returns the compiler’s exit status. On Linux the proxy replaces its own process, preserving its PID. On Windows the proxy launches the compiler and waits for it to exit.
`PLENTY_TOOLCHAIN` is set in that environment so nested proxies retain selection.

## Storage and recovery

`PLENTY_MANAGER_HOME` overrides the manager directory (must be absolute and
nonempty). On Windows the default is `%LOCALAPPDATA%\plenty-manager`. On Linux the manager uses the XDG data directory, falling back to `~/.local/share/plenty-manager`, and creates its directory with mode 0700.

```
bin/plenty-manager, bin/plenty, bin/plentyc
mutation.lock
locks/VERSION-HOST
toolchains/VERSION-HOST/artifact.json
toolchains/VERSION-HOST/payload/plenty-VERSION-HOST/bin/...
state-SEQUENCE
```

Compiler archives include their matching dataframe/linalg engines and notices;
this implementation requires both Linux engines and does not share engines
between releases. System linkers, SDKs and libc development packages remain the
user's responsibility. Ordinary extracted archives remain independently usable
by putting their `bin` on PATH; the manager does not alter that workflow.

State records are immutable JSON files, synced before atomic no-replace
publication. Readers select the highest sequence, so failed writes and interrupted
updates retain a complete prior default. A global mutation lock serializes
installation/update/default/removal/recovery, waiting up to 30 seconds. Installed
releases additionally use permanent per-identity lease locks; explicit descriptor
inheritance retains a shared lease through compiler execution and nested children.
Removal needs the exclusive lease. Tools launched through the proxies or `run` retain that lease; directly executing an internal managed compiler path bypasses this cooperation protocol and is unsupported. Manual archive installations remain separate from managed internal paths.

The journal is bounded to 10,000 manager-home entries. Before reaching that bound,
stop all manager/proxy processes, retain the highest valid `state-N` file, and
archive older state files outside the manager home. Retain the latest state because it carries the current default. Automatic compaction,
manager self-update, development toolchains and moving channels are deferred.
These bounds and state retention are implementation limits, not a second backlog.

The Apple Silicon qualification build writes the executable and state files to
exclusive scratch files in the private destination directory. After writing
and syncing, it renames the file to its final name with a no-replace check.
A normal write or rename failure removes the scratch file. A killed process
can leave a `.publish-<32 hex digits>` file beside the destination. Readers
ignore it, and it can be removed when no manager command is running.

On interruption, `.install-*` staging directories remain private and are never
listed or selected. `recover` removes them only while holding the mutation lock.
Missing selected compilers and corrupt state/identity receipts fail visibly rather than triggering a fallback. Dispatch does not rehash installed files on each call; the private manager home is trusted local state.
Authentication/installation failures leave an existing default unchanged.
Atomicity covers process interruption; power-loss durability across directory
entry persistence is not claimed.

## GitHub Releases downloads

The compiled repository is `plentylang/plenty`, matching the compiler repository's
release workflow. There is no runtime repository/mirror override.
Rebuild managers compiled for the former `cjrh/plenty` location: their strict
repository checks reject release URLs returned for `plentylang/plenty`. Existing
installed toolchains remain usable offline. `install X.Y.Z`
reads that repository's `vX.Y.Z` release through GitHub's HTTPS API. `update`
reads up to ten pages of 100 releases and selects the highest exact stable version
with both assets for this host; it ignores drafts, prereleases and unrelated tags.
It fails clearly if the complete listing exceeds that bound. Used API fields are
mandatory and typed; additional GitHub fields are accepted for compatibility.

The existing release workflow supplies:

```
plenty-X.Y.Z-x86_64-unknown-linux-gnu.tar.gz
plenty-X.Y.Z-x86_64-unknown-linux-gnu.tar.gz.sha256
```

The Windows manager selects `plenty-X.Y.Z-x86_64-pc-windows-msvc.zip`
and its `.zip.sha256` file. It requires `bin/plenty.exe`, `bin/plentyc.exe` and
`bin/plenty_dataframe_v1.dll` under the matching release directory. ZIP
extraction checks member sizes and CRCs before publishing the installation.

Both asset names and browser-download URLs must match the selected repository,
tag and host. The checksum file must identify that exact archive. SHA-256 and the
API's archive size detect inconsistent/truncated downloads; authentication comes
from GitHub HTTPS and the configured repository. Exact installs may select older
stable versions intentionally; update refuses to downgrade the current default.
There are no catalog signatures, trust roots, expiry checks or replay counters.

Every network hop uses system certificate and hostname verification. API redirects
are rejected. Asset redirects are followed at most five times, only over HTTPS
to the same repository's GitHub release path or GitHub's
`release-assets.githubusercontent.com`/`objects.githubusercontent.com` hosts.
No credentials are sent; HTTP downgrades, userinfo, fragments and nonstandard
ports are rejected. The default build enables these downloads directly.

Tests compile a separate build that maps the same canonical URLs to local fixture
responses. Runtime CLI/environment settings cannot enable fixture transport.
`build.py` records the selected repository and exact compiler/manager identities.

Each API response is bounded to 16 MiB, checksum files to 4 KiB, archives to 512 MiB, inflated content to 1 GiB,
entries to 50,000 and individual extracted files to 512 MiB. Downloads currently
use an owning bounded buffer before hashing and staging, so peak memory includes
the complete compressed archive. Gzip integrity is checked completely; archive
paths/layout are preflighted separately; confined extraction then rejects escaping
paths, links, special files and conflicting entries. No downloaded compiler or
hook executes during verification. Duplicate entries and unexpected release roots
are refused. A private stage containing payload and artifact receipt is published
atomically into the installation namespace, refusing identity conflicts.

## Validation scope

The suite uses real native manager executables and GitHub-shaped local release fixtures. It
exercises multiple releases/projects, precedence, strict pins, native argv bytes,
Unicode paths, nested/offline selection, status, active leases, explicit updates,
corruption, release filtering/pagination, repository and redirect policy, hostile
extraction and recovery.
Native setup/install/dispatch run with an empty PATH to demonstrate that runtime
installation needs no language/compiler/build tools. Fixture compilers are simple
local scripts; this does not qualify real published compiler archives or minimum
glibc compatibility. A live HTTPS check before the repository transfer installed the official `cjrh/plenty` v0.8.30 Linux archive,
including matching engines, verified its checksum and ran the selected compiler.
Release archives include the bootstrap compiler’s runtime and Rust notices.
Disk-exhaustion injection and physical interruption stress remain untested. The compiler prerequisite separately tests
PID preservation, terminating signals, byte arguments/environment, failed exec and
descriptor restoration.

## Acknowledgements

- [Rustup's toolchain-selection model](https://rust-lang.github.io/rustup/overrides.html) informed the interface; no Rustup
  code ships. Implementation uses Plenty's existing checked standard library.
