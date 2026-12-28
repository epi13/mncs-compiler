#!/bin/sh
# Link only the reviewed pair of generated translation units. Their
# private record layouts and function numbering are build-specific.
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
trap 'rm -f "$work/full.c" "$work/emitter.c" "$work/constructor"; rmdir "$work"' EXIT
cp -- "$exports/full.c" "$exports/emitter.c" "$work/"
cd "$work"
sha256sum --check <<'PINS'
e69930c3526568550672e18c4e1f45bd831cf43e9eb6512f33c669cea0ecd7e1  full.c
7a5465be5c2cd842de5ec20830daa44a80f878aaa5d525bf425e9d558907b08b  emitter.c
PINS
clang -std=c11 -O1 -I. "$here/source_stage.c" "$here/standalone.c" -o constructor -lm
chmod 500 constructor
ln -T -- constructor "$out"
