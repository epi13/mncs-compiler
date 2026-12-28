#!/bin/sh
# The private record layouts and function numbering depend on the reviewed export.
set -eu
if [ "$#" -ne 2 ]; then
    echo "usage: $0 EXPORT_DIRECTORY NEW_EXECUTABLE" >&2
    exit 2
fi
here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
exports=$(realpath -- "$1")
out=$(realpath -m -- "$2")
test ! -e "$2" && test ! -L "$2" || exit 2
work=$(mktemp -d -- "$(dirname -- "$out")/.native.XXXXXXXX")
trap 'rm -f "$work/project.c" "$work/constructor"; rmdir "$work"' EXIT
cp -- "$exports/project.c" "$work/"
cd "$work"
sha256sum --check <<'PINS'
82a30e9032003a4ea06115ee975d6ad85b9b38887f7896e323a441029cce9e79  project.c
PINS
clang -std=c11 -O1 -I. "$here/source_stage.c" "$here/standalone.c" -o constructor -lm
chmod 500 constructor
ln -T -- constructor "$out"
