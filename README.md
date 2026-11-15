# Plenty toolchain manager

A native manager written in Plenty, with offline compiler proxies, exact project
pins, side-by-side installations, signed catalogs and confined installation.
Linux x86_64 GNU is the initial implementation target. This local repository has
no remote and publishes nothing.

**Not ready for distribution:** the compiler prerequisite `Command.exec` must
first be merged and published. Release builds must pin that already published
compiler and adopt reviewed official HTTPS endpoints and an Ed25519 trust root.
The checked-in trust module deliberately has no key or endpoint. Its `install`
and `update` commands fail closed. Tests inject a separate fixture-only build;
production builds cannot enable fixture transport through an environment variable
or command-line argument. No private key or invented official key is committed.

## Build and qualification

Use a compiler containing the separately reviewed process-replacement prerequisite
(local Plenty issue #988). This development prototype uses unreleased compiler
source; it does not yet meet the proposal's published bootstrap-compiler gate.

```sh
python3 scripts/build.py --compiler /absolute/path/to/plenty --out target/native
PLENTY_MANAGER_COMPILER=/absolute/path/to/plenty python3 -B -m unittest discover -s tests -v
```

The test-only signer needs `requirements-dev.txt`; neither Python, cryptography,
Rust, Cargo nor a Plenty compiler is needed to run the native manager. The build
receipt records exact compiler/manager SHA-256 identities and compiler version.
Only native Linux x86_64 GNU builds are admitted. ARM, macOS and Windows manager
binaries remain unqualified even though compiler release archives exist there.

## Setup and commands

Run the downloaded native `plenty-manager setup`. It copies itself into its
private per-user `bin` directory, creates `plenty` and `plentyc` symlink proxies,
and prints the directory to add to PATH. It never edits shell startup files.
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
that a signed manager catalog for that version has been published. Selection is
explicit `run`, then `PLENTY_TOOLCHAIN`, nearest pin from cwd upward, then default.
Unknown fields, malformed TOML, missing versions, ranges/channels and leading
zeros fail. Each numeric version part is capped at nine decimal digits. Invalid
higher-priority selections never fall through. Discovery does not follow source
filenames, dependency pins or `--manifest-path`. `package.plenty-version` retains
its minimum-compatibility meaning.

Dispatch, show, list, default and remove do not read the catalog or use networking.
No invocation silently installs anything. Missing selections print the exact
install command. Run accepts only `plenty` and `plentyc`, uses the absolute
installation path, preserves cwd/environment/native argument bytes and streams,
and replaces its own process. PID, signals and status pass directly through.
`PLENTY_TOOLCHAIN` is set in that environment so nested proxies retain selection.

## Storage and recovery

`PLENTY_MANAGER_HOME` overrides the manager directory (must be absolute and
nonempty). Otherwise use the XDG data directory, falling back to
`~/.local/share/plenty-manager`. Directory creation restricts the manager directory
to mode 0700; native-byte paths and Unicode work on the admitted host.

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
archive older state files outside the manager home. Never delete the latest state:
it carries the release-metadata replay high-water mark. Automatic compaction,
manager self-update, development toolchains and moving channels are deferred.
These bounds and state retention are implementation limits, not a second backlog.

On interruption, `.install-*` staging directories remain private and are never
listed or selected. `recover` removes them only while holding the mutation lock.
Missing selected compilers and corrupt state/identity receipts fail visibly rather than triggering a fallback. Dispatch does not rehash installed files on each call; the private manager home is trusted local state.
Authentication/installation failures leave an existing default unchanged.
Atomicity covers process interruption; power-loss durability across directory
entry persistence is not claimed.

## Release metadata and trust contract prepared for review

No production trust decision is silently assumed. Build configuration uses exactly
`endpoint`, `artifact_prefix`, `key_id`, `public_key_hex`. Both URLs must be HTTPS,
without credentials/query/fragment; the artifact prefix ends in `/`. Every download
uses verified system TLS, disallows redirects, and stays at the compiled endpoint
or artifact prefix. Runtime mirror/key overrides do not exist.

The envelope is strict JSON with `key_id`, canonical padded-base64 `payload`, and
64-byte Ed25519 `signature`. Ed25519 authenticates the exact decoded payload bytes;
no JSON canonicalization is required by verification. The payload is strict JSON:

```json
{"schema":1,"sequence":1,"expires":1795000000,"artifacts":[{"version":"0.8.30","host":"x86_64-unknown-linux-gnu","url":"https://distribution.example.invalid/releases/plenty-0.8.30-x86_64-unknown-linux-gnu.tar.gz","size":1234,"sha256":"0000000000000000000000000000000000000000000000000000000000000000"}]}
```

That is a schema illustration; its URL, identity, expiry and digest are not a real
release. Catalogs expire within 31 days, use a positive monotonic sequence and
reject duplicate identities. Persisted sequence/digest reject rollback and same-
sequence equivocation. Exact installs may intentionally select older compilers;
update cannot downgrade the default. A fresh manager with no persisted state is
protected by signature/expiry, not by knowledge of a sequence it has never seen.
The trusted system clock and retention of manager state are explicit assumptions.

Key distribution/rotation is by an explicitly verified manager-binary replacement
with the new reviewed public key. There is no online trust-root replacement or
self-update protocol. An official operational key handoff and recovery procedure
must be adopted before publishing an automatic installer. Existing trust revocation
requires replacing that binary; this is a deliberately limited initial mechanism.

`build.py --trust reviewed.json` compiles those reviewed values. `catalog.py payload`
creates exact artifact records, size and SHA-256; an offline signer signs the exact
payload bytes; `catalog.py envelope` wraps that 64-byte signature. The helper never
reads private keys or publishes releases. Old exact-version artifacts must remain
in later catalogs if installation of those versions remains supported.

Metadata is bounded to 1 MiB, archives to 512 MiB, inflated content to 1 GiB,
entries to 50,000 and individual extracted files to 512 MiB. Downloads currently
use an owning bounded buffer before hashing and staging, so peak memory includes
the complete compressed archive. Gzip integrity is checked completely; archive
paths/layout are preflighted separately; confined extraction then rejects escaping
paths, links, special files and conflicting entries. No downloaded compiler or
hook executes during verification. Duplicate entries and unexpected release roots
are refused. A private stage containing payload and artifact receipt is published
atomically into the installation namespace, refusing identity conflicts.

## Validation scope

The suite uses real native manager executables and signed local archives. It
exercises multiple releases/projects, precedence, strict pins, native argv bytes,
Unicode paths, nested/offline selection, status, active leases, explicit updates,
corruption, replay/signature/expiry failure, hostile extraction and recovery.
Native setup/install/dispatch run with an empty PATH to demonstrate that runtime
installation needs no language/compiler/build tools. Fixture compilers are simple
local scripts; this does not qualify real published compiler archives or minimum
glibc compatibility. Real official HTTPS distribution, production key operations,
minimum-host packaging (including runtime/Rust third-party notices), disk-exhaustion injection and physical interruption stress
remain release qualification gates. The compiler prerequisite separately tests
PID preservation, terminating signals, byte arguments/environment, failed exec and
descriptor restoration.

## Acknowledgements

- [Rustup's toolchain-selection model](https://rust-lang.github.io/rustup/overrides.html) informed the interface; no Rustup
  code ships. Implementation uses Plenty's existing checked standard library.
