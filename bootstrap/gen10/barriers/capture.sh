#!/usr/bin/env bash
set -euo pipefail
here=$(dirname "$0")
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
mkdir "$work/files"
echo '[]' > "$work/args.json"
for mode in create replace; do
    if [[ $mode == replace ]]; then
        printf 'old contents with a longer tail' > "$work/files/note.txt"
    fi
    MNCS_NATIVE_APPLICATION_CACHE_DIR="$work/cache" "$1" call "$here/../file_sync.mncs" \
        --module proofs.file_sync --function save --args "$work/args.json" \
        --grant-fs "fs_root=$work/files" > "$work/report"
    "$1" run-app "$here/app.json" --no-cache --library "$2" --step-budget 128000000 \
        --grant-fs "fs_root=$work/files" < "$work/report"
done
