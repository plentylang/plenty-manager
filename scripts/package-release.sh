#!/usr/bin/env bash
# Run in the pinned x86_64 manylinux 2.28 image, from the checkout root.
set -euo pipefail
tag=${1:?expected manager tag}
bootstrap_dir=${2:?expected directory containing the published compiler archive}
out=${3:?expected output directory}
python=/opt/python/cp311-cp311/bin/python
version=$("$python" -c 'import tomllib; print(tomllib.load(open("plenty.toml","rb"))["package"]["version"])')
[[ "$tag" == "v$version" && $(uname -m) == x86_64 && $(getconf GNU_LIBC_VERSION) == "glibc 2.28" ]]
host=x86_64-unknown-linux-gnu
compiler=plenty-0.9.3-$host
archive=$compiler.tar.gz
digest=9138f74dc411f15838653871a3a96bfd8575efa22a61b8de90b053753ae5e156
(cd "$bootstrap_dir" && echo "$digest  $archive" | sha256sum -c -)
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
tar -xzf "$bootstrap_dir/$archive" -C "$stage"
export PLENTY_MANAGER_COMPILER="$stage/$compiler/bin/plenty"
"$python" -B -m unittest discover -s tests -v
name=plenty-manager-$version-$host
root="$stage/$name"
"$python" scripts/build.py --compiler "$PLENTY_MANAGER_COMPILER" --out "$root"
cp README.md LICENSE-APACHE LICENSE-MIT "$root/"
cp -r "$stage/$compiler/licenses" "$stage/$compiler/THIRD-PARTY-NOTICES.md" "$root/"
export PLENTY_MANAGER_HOME="$stage/home"
"$root/plenty-manager" setup
"$PLENTY_MANAGER_HOME/bin/plenty-manager" list
mkdir -p "$out"
out=$(realpath "$out")
tar -C "$stage" -czf "$out/$name.tar.gz" "$name"
(cd "$out" && sha256sum "$name.tar.gz" > "$name.tar.gz.sha256")
hash=$(sha256sum "$out/$name.tar.gz" | cut -d' ' -f1)
sed -e "s/@VERSION@/$version/g" -e "s/@SHA256@/$hash/g" scripts/install.sh.in > "$out/install.sh"

# Exercise the public installer against these exact bytes before publication.
mkdir "$stage/transport"
cat > "$stage/transport/curl" <<'SH'
#!/bin/sh
set -eu
while [ "$#" -gt 0 ] && [ "$1" != -o ]; do shift; done
[ "$#" -eq 2 ]
cp "$MANAGER_TEST_ARCHIVE" "$2"
SH
chmod +x "$stage/transport/curl"
export PLENTY_MANAGER_HOME="$stage/installer-home"
export MANAGER_TEST_ARCHIVE="$out/$name.tar.gz"
PATH="$stage/transport:$PATH" sh "$out/install.sh"
"$PLENTY_MANAGER_HOME/bin/plenty-manager" list
