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
python=${MNCS_PYTHON:-python3}
if [ -z "${MNCS_PYTHON:-}" ] && ! command -v python3 >/dev/null; then python=python3.14; fi
"$python" -I check_static_proofs.py "$stage/bin/mncs-gen10" >"$stage/static-proofs.log"
if [ -e "$root" ]; then
    test -f "$root/install-test.json" && test ! -L "$root" || exit 1
    mv "$root" "$stage.previous"
fi
mv "$stage" "$root" || { test ! -d "$stage.previous" || mv "$stage.previous" "$root"; exit 1; }
if [ ! -L "$link" ]; then ln -s "$root/bin/mncs-gen10" "$link"; fi
"$link" --version
