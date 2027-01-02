#!/bin/sh
# Run in the unpacked release directory, after authenticating the archive.
set -eu
umask 022
prefix=${1:-/usr/local}
case "$prefix" in /*) ;; *) echo "absolute prefix required" >&2; exit 2;; esac
root=$prefix/lib/mncs-gen10
test -x bin/mncs-gen10 && test -d mncs-stdlib/library && test -d mncs-test/native
mkdir -p "$prefix/bin" "$prefix/lib"
link=$prefix/bin/mncs-gen10
if [ -e "$link" ] || [ -L "$link" ]; then
    test "$(readlink "$link")" = "$root/bin/mncs-gen10" || { echo "unmanaged command at $link" >&2; exit 1; }
fi
stage=$(mktemp -d "$prefix/lib/.gen10.XXXXXXXX")
cp -R bin mncs-stdlib mncs-test "$stage/"
chmod -R a+rX,go-w "$stage"
chmod 755 "$stage" "$stage/bin/mncs-gen10"
"$stage/bin/mncs-gen10" test probe.mncs --library "$stage/mncs-test/native" --library "$stage/mncs-stdlib/library" --format json >"$stage/install-test.json"
grep -q '"classification": "passed"' "$stage/install-test.json"
grep -q '"fallback": false' "$stage/install-test.json"
mkdir "$stage/proofs"
timeout -s KILL 60 "$stage/bin/mncs-gen10" obligations static_proofs.mncs >"$stage/proofs/report"
"$stage/bin/mncs-gen10" run-app proof_gate.json --no-cache --library "$stage/mncs-stdlib/library" \
    --step-budget 128000000 --grant-fs fs_root="$stage/proofs" --grant-sha256 binary="$stage/bin/mncs-gen10" \
    </dev/null >"$stage/static-proofs.log"
if [ -e "$root" ]; then
    test -f "$root/install-test.json" && test ! -L "$root" || exit 1
    mv "$root" "$stage.previous"
fi
mv "$stage" "$root" || { test ! -d "$stage.previous" || mv "$stage.previous" "$root"; exit 1; }
if [ ! -L "$link" ]; then ln -s "$root/bin/mncs-gen10" "$link"; fi
"$link" --version
