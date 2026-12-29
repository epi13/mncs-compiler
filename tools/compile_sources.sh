#!/usr/bin/env bash
# Fedora file transport for the --sources --raw entry. No source parsing,
# fingerprint computation, block selection or image conversion happens here.
set -euo pipefail
export LC_ALL=C
umask 077
magic=MNCSVM01
if [[ ${1:-} == --binary64 ]]; then magic=MNCSFP01; shift; fi
if (( $# < 4 || $# > 67 )); then
    echo 'usage: compile_sources.sh [--binary64] COMPILER TARGET NEW_OUTPUT SOURCE...' >&2
    exit 2
fi
compiler=$1 target=$2 output=$3
shift 3
(( ${#target} > 0 && ${#target} <= 512 )) || exit 2
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
word() {
    local n=$1 j octet
    for ((j=0; j<8; j++)); do
        printf -v octet '%03o' "$((n & 255))"
        printf '%b' "\\$octet"
        n=$((n >> 8))
    done
}
text() {
    word "${#1}"
    printf '%s' "$1"
}
{
    word "$#"
    index=0 pages=0
    for file in "$@"; do
        [[ -f $file ]] || exit 2
        printf -v key '%02d_%s' "$index" "${file##*/}"
        (( ${#key} <= 256 )) || exit 2
        # Snapshot each file once, reading one extra byte to detect excess.
        head -c 1048577 -- "$file" > "$work/$index"
        size=$(stat -c %s "$work/$index")
        (( size > 0 && size <= 1048576 )) || exit 2
        pages=$((pages + (size+1023)/1024))
        (( pages <= 4096 )) || exit 2
        text "$key"
        word "$size"
        index=$((index+1))
    done
    word "$pages"
    for ((i=0; i<index; i++)); do
        size=$(stat -c %s "$work/$i")
        for ((off=0; off<size; off+=1024)); do
            word "$((size-off < 1024 ? size-off : 1024))"
            dd if="$work/$i" bs=1024 skip="$((off/1024))" count=1 status=none
        done
    done
    text "$target"
} > "$work/input"
"$compiler" "$work/input" "$work/image"
size=$(stat -c %s "$work/image")
(( size >= 52 && size <= 4096 )) || { echo 'image refused' >&2; exit 1; }
[[ $(head -c 8 "$work/image") == "$magic" ]] || exit 1
hash=$(tail -c +41 "$work/image" | sha256sum)
pin=$(od -An -tx1 -j8 -N32 -v "$work/image" | tr -d ' \n')
[[ ${hash%% *} == "$pin" ]] || exit 1
# Publish only a verified image. Refuse an existing destination.
publish=$(mktemp -d -- "$(dirname -- "$output")/.mncs-image.XXXXXXXX")
trap 'rm -rf -- "$work" "$publish"' EXIT
cp -- "$work/image" "$publish/image"
ln -T -- "$publish/image" "$output"
printf '%s\n' "$pin"
