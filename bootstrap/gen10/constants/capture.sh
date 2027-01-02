#!/usr/bin/env bash
# The Windows runner lacks process_run. Forward raw bytes and exit codes
# to the same MNCS checker on both platforms.
set -euo pipefail
here=$(dirname "$0")
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
for source in "$here"/fixtures/*.mncs "$here"/../module_constants.mncs; do
    name=${source##*/}
    status=0
    timeout 60 "$1" canonicalize "$source" > "$work/output" || status=$?
    mv "$work/output" "$work/${name%.mncs}.$status"
done
"$1" run-app "$here/app.json" --no-cache --library "$2" --step-budget 128000000 \
    --grant-fs "fs_root=$work" </dev/null
