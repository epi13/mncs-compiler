#!/usr/bin/env bash
# Binary transport for the grant-free MNCS source constructor. Use a fresh
# output name in a trusted directory. No intermediate image is materialized.
set -euo pipefail
umask 077
export LC_ALL=C
if (( $# != 6 )); then
    echo 'usage: construct.sh VM_REPO STDLIB_LIBRARY SOURCE TARGET IMAGE_PIN NEW_ELF' >&2
    exit 2
fi
here=$(cd "$(dirname "$0")" && pwd)
vm=$1 std=$2 source=$3 target=$4 pin=$5 out=$6
[[ -f "$source" && ! -e "$out" && ! -L "$out" ]] || exit 2
[[ "$pin" =~ ^[0-9a-f]{64}$ ]] || exit 3
work=$(mktemp -d -- "$(dirname -- "$out")/.mncs-source.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
mkdir -p "$work/lib/mncs/compiler"
cp "$here/emit.mncs" "$work/lib/mncs/compiler/native_image.mncs"
mncs-gen10 run-app "$here/source.json" --no-cache --library "$work/lib" \
    --library "$here/../../src" --library "$vm/src" --library "$std" \
    --step-budget 100000000 -- "${source##*/}" "$target" "$pin" \
    <"$source" >"$work/filter"
[[ -s "$work/filter" ]] || exit 4
chmod 500 "$work/filter"
ln -T -- "$work/filter" "$out"
