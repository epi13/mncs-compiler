#!/usr/bin/env bash
# Forward raw streams and status to MNCS, including on Windows without process_run.
set -euo pipefail
here=$(dirname "$0")
cli=$1
library=$2
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
mkdir "$work/results"
"$cli" run-app "$here/packet.json" --no-cache --library "$library" </dev/null >"$work/packet"
capture() {
    local base="$work/results/$1" descriptor=$2 size=$3 status=0
    shift 3
    head -c "$size" "$work/packet" >"$work/input"
    timeout 300 "$cli" run-app "$here/$descriptor.json" --library "$library" --cache-dir "$work/cache" "$@" \
        <"$work/input" >"$work/output" 2>"$base.err" || status=$?
    mv "$work/output" "$base.out.$status"
}
case $3 in
    application)
        capture 0 default 1024
        capture 1 default 1025
        capture 2 large 1025
        capture 3 large 4096
        capture 4 large 4097
        capture 5 zero 0
        capture 6 zero 1
        capture 7 invalid 1
        capture 8 negative 1
        ;;
    process)
        grant=(--grant-process copier=/usr/bin/cat -- /usr/bin/cat)
        capture 0 process 1158 -- /usr/bin/cat
        capture 1 process 1158 "${grant[@]}"
        capture 2 process 1158 "${grant[@]}" chunks
        capture 3 process 4096 "${grant[@]}" chunks
        capture 4 process 4097 "${grant[@]}"
        ;;
    *) exit 2 ;;
esac
"$cli" run-app "$here/verify.json" --no-cache --library "$library" --step-budget 128000000 \
    --grant-fs "fs_root=$work/results" -- "$3" </dev/null
